use lab_protocol::Job;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let line = std::io::stdin()
        .lines()
        .next()
        .ok_or("expected one job")??;
    let job: Job = Job::decode(line.as_bytes())?;
    println!("{}", job.encode()?);
    Ok(())
}
