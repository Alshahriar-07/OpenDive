//! Windows resources for the Opendive executables: icon and version metadata.
fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=../../assets/opendive.ico");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }
    let mut res = winresource::WindowsResource::new();
    res.set_icon("../../assets/opendive.ico");
    res.set("ProductName", "Opendive");
    res.set("FileDescription", "Opendive");
    res.set("CompanyName", "Eagox Studio");
    res.set("LegalCopyright", "MIT License");
    res.set("FileVersion", "1.1.0.0");
    res.set("ProductVersion", "1.1.0");
    if let Err(e) = res.compile() {
        println!("cargo:warning=could not compile Windows resources: {e}");
    }
}
