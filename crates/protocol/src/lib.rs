mod model;
pub use model::*;

impl Job {
    pub fn decode(input: &[u8]) -> serde_json::Result<Self> {
        serde_json::from_slice(input)
    }
    pub fn encode(&self) -> serde_json::Result<String> {
        serde_json::to_string(self)
    }
}

impl Receipt {
    pub fn encode(&self) -> serde_json::Result<Vec<u8>> {
        serde_json::to_vec(self)
    }
    pub fn encode_list(items: &[Self]) -> serde_json::Result<Vec<u8>> {
        serde_json::to_vec(items)
    }
}
