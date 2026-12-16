use lab_service::Handler;
use std::{future::Future, sync::Arc};
use tokio::net::TcpListener;
use tokio_stream::wrappers::TcpListenerStream;

type Shutdown = std::pin::Pin<Box<dyn Future<Output = ()> + Send + 'static>>;

pub async fn http<F: Future<Output = ()> + Send + 'static>(
    listener: TcpListener,
    handler: Arc<dyn Handler>,
    stop: F,
) -> std::io::Result<()> {
    serve_http(listener, handler, Box::pin(stop)).await
}

async fn serve_http(
    listener: TcpListener,
    handler: Arc<dyn Handler>,
    stop: Shutdown,
) -> std::io::Result<()> {
    axum::serve(listener, lab_console::router(handler))
        .with_graceful_shutdown(stop)
        .await
}
pub async fn health<F: Future<Output = ()> + Send + 'static>(
    listener: TcpListener,
    stop: F,
) -> Result<(), tonic::transport::Error> {
    serve_health(listener, Box::pin(stop)).await
}

async fn serve_health(
    listener: TcpListener,
    stop: Shutdown,
) -> Result<(), tonic::transport::Error> {
    let (_reporter, service) = tonic_health::server::health_reporter();
    tonic::transport::Server::builder()
        .add_service(service)
        .serve_with_incoming_shutdown(TcpListenerStream::new(listener), stop)
        .await
}
