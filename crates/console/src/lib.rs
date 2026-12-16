use axum::{
    Json, Router,
    extract::State,
    response::{IntoResponse, Response},
    routing::get,
};
use lab_protocol::{Job, Receipt};
use lab_service::Handler;
use std::sync::Arc;

type Api = Arc<dyn Handler>;
pub fn router(handler: Api) -> Router {
    Router::new()
        .route("/jobs", get(list).post(submit))
        .with_state(handler)
}
async fn list(State(api): State<Api>) -> Response {
    json_response(Receipt::encode_list(&api.list().await))
}
async fn submit(State(api): State<Api>, Json(job): Json<Job>) -> Response {
    json_response(api.submit(job).await.encode())
}

fn json_response(encoded: serde_json::Result<Vec<u8>>) -> Response {
    use axum::http::{StatusCode, header};
    match encoded {
        Ok(bytes) => ([(header::CONTENT_TYPE, "application/json")], bytes).into_response(),
        Err(error) => (StatusCode::INTERNAL_SERVER_ERROR, error.to_string()).into_response(),
    }
}
