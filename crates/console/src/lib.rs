use axum::{
    Json, Router,
    extract::State,
    response::{IntoResponse, Response},
    routing::get,
};
use lab_protocol::Job;
use lab_service::Handler;
use std::sync::Arc;

type Api = Arc<dyn Handler>;
pub fn router(handler: Api) -> Router {
    Router::new()
        .route("/jobs", get(list).post(submit))
        .with_state(handler)
}
async fn list(State(api): State<Api>) -> Response {
    Json(api.list().await).into_response()
}
async fn submit(State(api): State<Api>, Json(job): Json<Job>) -> Response {
    Json(api.submit(job).await).into_response()
}
