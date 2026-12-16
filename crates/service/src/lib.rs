use async_trait::async_trait;
use lab_storage::{Job, Receipt, Store};
use std::sync::Arc;
use tokio::sync::{Mutex, broadcast, mpsc, oneshot};

#[async_trait]
pub trait Handler: Send + Sync {
    async fn submit(&self, job: Job) -> Receipt;
    async fn list(&self) -> Vec<Receipt>;
}

pub struct Request {
    pub job: Job,
    pub reply: oneshot::Sender<Receipt>,
}
pub struct Application {
    store: Mutex<Store>,
    events: broadcast::Sender<Receipt>,
    queue: mpsc::Sender<Request>,
}
impl Application {
    pub fn start() -> Arc<Self> {
        let (queue, mut requests) = mpsc::channel::<Request>(32);
        let (events, _) = broadcast::channel(32);
        let app = Arc::new(Self {
            store: Mutex::new(Store::default()),
            events,
            queue,
        });
        let weak = Arc::downgrade(&app);
        tokio::spawn(async move {
            while let Some(req) = requests.recv().await {
                let Some(app) = weak.upgrade() else { break };
                let receipt = app.store.lock().await.submit(req.job);
                let _ = app.events.send(receipt.clone());
                let _ = req.reply.send(receipt);
            }
        });
        app
    }
    pub fn subscribe(&self) -> broadcast::Receiver<Receipt> {
        self.events.subscribe()
    }
}
#[async_trait]
impl Handler for Application {
    async fn submit(&self, job: Job) -> Receipt {
        let (reply, rx) = oneshot::channel();
        self.queue
            .send(Request { job, reply })
            .await
            .expect("queue worker stopped");
        rx.await.expect("worker dropped reply")
    }
    async fn list(&self) -> Vec<Receipt> {
        self.store.lock().await.list()
    }
}

macro_rules! adapter {
    ($name:ident) => {
        pub struct $name(pub Arc<Application>);
        #[async_trait]
        impl Handler for $name {
            async fn submit(&self, job: Job) -> Receipt {
                self.0.submit(job).await
            }
            async fn list(&self) -> Vec<Receipt> {
                self.0.list().await
            }
        }
    };
}
adapter!(PublicApi);
adapter!(AdminApi);
adapter!(WorkerApi);
adapter!(ReplayApi);

pub fn decode_job(text: &str) -> serde_json::Result<Job> {
    serde_json::from_slice(text.as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[tokio::test]
    async fn adapters_share_state() {
        let app = Application::start();
        let mut events = app.subscribe();
        let job =
            decode_job(r#"{"id":1,"task":{"kind":"count","text":"αβ"},"labels":[]}"#).unwrap();
        let receipt = PublicApi(app.clone()).submit(job).await;
        assert_eq!(receipt.result, Some(2));
        assert_eq!(events.recv().await.unwrap(), receipt);
        for handler in [
            &AdminApi(app.clone()) as &dyn Handler,
            &WorkerApi(app.clone()),
            &ReplayApi(app),
        ] {
            assert_eq!(handler.list().await, vec![receipt.clone()]);
        }
    }
}
