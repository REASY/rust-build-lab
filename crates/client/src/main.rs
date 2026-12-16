use lab_protocol::Job;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let line = std::io::stdin()
        .lines()
        .next()
        .ok_or("expected one job")??;
    let job: Job = serde_json::from_slice(line.as_bytes())?;
    println!("{}", serde_json::to_string(&job)?);
    Ok(())
}
