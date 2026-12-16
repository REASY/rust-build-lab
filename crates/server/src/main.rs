use lab_service::{Application, PublicApi};
use std::sync::Arc;
use tokio::net::TcpListener;
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let http = TcpListener::bind("127.0.0.1:8080").await?;
    let health = TcpListener::bind("127.0.0.1:8081").await?;
    let handler = Arc::new(PublicApi(Application::start()));
    let (tx, rx) = tokio::sync::watch::channel(false);
    let mut a = rx.clone();
    let mut b = rx;
    let api = lab_task::spawn(lab_transport::http(http, handler, async move {
        let _ = a.changed().await;
    }));
    let grpc = lab_task::spawn(lab_transport::health(health, async move {
        let _ = b.changed().await;
    }));
    eprintln!("HTTP 127.0.0.1:8080, gRPC health 127.0.0.1:8081");
    tokio::signal::ctrl_c().await?;
    tx.send(true)?;
    api.await??;
    grpc.await??;
    Ok(())
}
