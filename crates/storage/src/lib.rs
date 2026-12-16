mod model;
pub use model::*;
use std::{collections::BTreeMap, io, path::Path};

#[derive(Default)]
pub struct Store(BTreeMap<u64, Receipt>);

impl Store {
    pub fn submit(&mut self, job: Job) -> Receipt {
        let receipt = Receipt {
            result: job.task.evaluate(),
            job,
        };
        self.0.insert(receipt.job.id, receipt.clone());
        receipt
    }
    pub fn list(&self) -> Vec<Receipt> {
        self.0.values().cloned().collect()
    }
    pub fn save(&self, path: impl AsRef<Path>) -> io::Result<()> {
        let bytes = serde_json::to_vec(&self.list())?;
        std::fs::write(path.as_ref(), bytes)
    }
}
