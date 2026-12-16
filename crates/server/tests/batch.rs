use crate::support;
#[tokio::test]
async fn batch_round_trip() {
    let job = r#"{"id":1,"task":{"kind":"batch","jobs":[{"id":2,"task":{"kind":"sum","values":[7]},"labels":[]}]},"labels":[]}"#;
    let (post, get) = support::round_trip(job).await;
    let expected = format!(r#"{{"job":{},"result":7}}"#, job);
    assert!(post.starts_with("HTTP/1.1 200"));
    assert!(
        post.to_lowercase()
            .contains("content-type: application/json")
    );
    assert_eq!(post.split_once("\r\n\r\n").unwrap().1, expected);
    assert_eq!(
        get.split_once("\r\n\r\n").unwrap().1,
        format!("[{expected}]")
    );
}
