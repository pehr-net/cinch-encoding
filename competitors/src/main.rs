//! Does one thing to one file, once, with encoding_rs: `one OP LABEL FILE`, as bench/one.cinch says.
use encoding_rs::Encoding;

fn main() {
    let words: Vec<String> = std::env::args().collect();
    let [_, op, label, path] = &words[..] else { std::process::exit(64) };
    let (Some(encoding), Ok(data)) = (Encoding::for_label(label.as_bytes()), std::fs::read(path)) else {
        std::process::exit(64)
    };
    let size = match op.as_str() {
        "decode" => encoding.decode(&data).0.len(),
        // SAFETY: bench/count.py writes UTF-8 for this; the crate takes a `str`, so its caller has checked.
        "encode" => encoding.encode(unsafe { std::str::from_utf8_unchecked(&data) }).0.len(),
        "valid" => Encoding::utf8_valid_up_to(&data),
        "read" => data.len(),
        _ => std::process::exit(64),
    };
    print!("{size}");
}
