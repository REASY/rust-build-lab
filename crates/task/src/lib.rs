use std::{future::Future, pin::Pin};
use tokio::task::JoinHandle;

pub fn spawn<T: Send + 'static>(task: impl Future<Output = T> + Send + 'static) -> JoinHandle<T> {
    let boxed: Pin<Box<dyn Future<Output = T> + Send + 'static>> = Box::pin(task);
    tokio::spawn(boxed)
}
