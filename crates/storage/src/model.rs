use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Job {
    pub id: u64,
    pub task: Task,
    pub labels: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Task {
    Sum { values: Vec<i64> },
    Count { text: String },
    Batch { jobs: Vec<Job> },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Receipt {
    pub job: Job,
    pub result: Option<i64>,
}

impl Task {
    pub fn evaluate(&self) -> Option<i64> {
        match self {
            Self::Sum { values } => values.iter().copied().try_fold(0_i64, i64::checked_add),
            Self::Count { text } => i64::try_from(text.chars().count()).ok(),
            Self::Batch { jobs } => jobs
                .iter()
                .try_fold(0_i64, |n, j| n.checked_add(j.task.evaluate()?)),
        }
    }
}
