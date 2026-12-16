use lab_service::{Application, PublicApi};
use std::sync::Arc;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
};
pub async fn round_trip(body: &str) -> (String, String) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let (tx, rx) = tokio::sync::oneshot::channel();
    let server = lab_task::spawn(lab_transport::http(
        listener,
        Arc::new(PublicApi(Application::start())),
        async move {
            let _ = rx.await;
        },
    ));
    let mut responses = Vec::new();
    for (method, payload) in [("POST", body), ("GET", "")] {
        let mut stream = TcpStream::connect(addr).await.unwrap();
        let request = format!(
            "{method} /jobs HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{payload}",
            payload.len()
        );
        stream.write_all(request.as_bytes()).await.unwrap();
        let mut reply = String::new();
        stream.read_to_string(&mut reply).await.unwrap();
        responses.push(reply);
    }
    tx.send(()).unwrap();
    server.await.unwrap().unwrap();
    (responses.remove(0), responses.remove(0))
}
