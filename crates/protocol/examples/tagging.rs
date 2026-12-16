//! Compare representations without changing the public job format.
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Debug, PartialEq)]
#[cfg_attr(not(feature = "external-demo"), serde(tag = "kind"))]
#[serde(rename_all = "snake_case")]
enum Command {
    Start { id: u64, labels: Vec<String> },
    Cancel { id: u64 },
    Group { commands: Vec<Command> },
}

fn main() -> serde_json::Result<()> {
    let command = Command::Group {
        commands: vec![
            Command::Start {
                id: 1,
                labels: vec![],
            },
            Command::Cancel { id: 1 },
        ],
    };
    let data = serde_json::to_string(&command)?;
    assert_eq!(command, serde_json::from_slice(data.as_bytes())?);
    println!("{data}");
    Ok(())
}
