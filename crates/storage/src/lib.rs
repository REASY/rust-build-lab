pub use lab_protocol::*;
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
        self.save_path(path.as_ref())
    }

    fn save_path(&self, path: &Path) -> io::Result<()> {
        let bytes = Receipt::encode_list(&self.list())?;
        std::fs::write(path, bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn snapshot_accepts_borrowed_and_owned_paths() {
        let store = Store::default();
        let dir = std::env::temp_dir().join(format!("lab-test-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("jobs.json");
        store.save(&path).unwrap();
        assert_eq!(std::fs::read(&path).unwrap(), b"[]");
        store.save(path.clone()).unwrap();
        assert_eq!(std::fs::read(&path).unwrap(), b"[]");
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }
}
