use std::process::ExitCode;

fn usage() -> String {
    "usage: dds-dwg-extract --input FILE [--output FILE] [--max-entities N] [--max-file-bytes N] [--scene]\n       dds-dwg-extract --schema\n"
        .to_string()
}

fn parse_args() -> Result<(String, Option<String>, usize, u64, bool), String> {
    let mut args = std::env::args().skip(1);
    let mut input = None;
    let mut output = None;
    let mut max_entities = 2_000_000usize;
    let mut max_file_bytes = 0u64;
    let mut scene = false;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--input" => input = args.next(),
            "--output" => output = args.next(),
            "--max-entities" => {
                max_entities = args
                    .next()
                    .ok_or("missing --max-entities value")?
                    .parse()
                    .map_err(|_| "invalid --max-entities")?;
            }
            "--max-file-bytes" => {
                max_file_bytes = args
                    .next()
                    .ok_or("missing --max-file-bytes value")?
                    .parse()
                    .map_err(|_| "invalid --max-file-bytes")?;
            }
            "--scene" => scene = true,
            "-h" | "--help" => return Err(usage()),
            other => return Err(format!("unknown argument: {other}\n{}", usage())),
        }
    }
    Ok((
        input.ok_or("missing --input")?,
        output,
        max_entities,
        max_file_bytes,
        scene,
    ))
}

fn main() -> ExitCode {
    if std::env::args().skip(1).any(|arg| arg == "--schema") {
        println!("{}", dds_dwg_extract::scene::scene_schema());
        return ExitCode::SUCCESS;
    }
    let (input, output, max_entities, max_file_bytes, scene_mode) = match parse_args() {
        Ok(values) => values,
        Err(message) => {
            eprintln!("{message}");
            return ExitCode::from(2);
        }
    };
    if let Some(ref output_path) = output {
        if std::fs::canonicalize(&input).ok() == std::fs::canonicalize(output_path).ok() {
            eprintln!("refusing to overwrite the source DWG");
            return ExitCode::from(2);
        }
    }
    if scene_mode {
        return match dds_dwg_extract::scene::extract_scene_file(&input, max_entities) {
            Ok(scene) => match serde_json::to_string(&scene) {
                Ok(json) => {
                    if let Some(path) = output {
                        if std::fs::write(path, json).is_err() {
                            return ExitCode::from(3);
                        }
                    } else {
                        println!("{json}");
                    }
                    ExitCode::SUCCESS
                }
                Err(_) => ExitCode::from(3),
            },
            Err(err) => {
                eprintln!("scene failed: {err}");
                ExitCode::from(1)
            }
        };
    }
    match dds_dwg_extract::extract_file(&input, max_entities, max_file_bytes) {
        Ok(artifact) => match serde_json::to_string(&artifact) {
            Ok(json) => {
                if let Some(path) = output {
                    if let Err(err) = std::fs::write(&path, json) {
                        eprintln!("write failed: {err}");
                        return ExitCode::from(3);
                    }
                } else {
                    println!("{json}");
                }
                ExitCode::SUCCESS
            }
            Err(err) => {
                eprintln!("serialize failed: {err}");
                ExitCode::from(3)
            }
        },
        Err(err) => {
            eprintln!("extract failed: {err}");
            ExitCode::from(1)
        }
    }
}
