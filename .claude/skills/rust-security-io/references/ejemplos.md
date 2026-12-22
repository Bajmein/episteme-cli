# Ejemplos verificados

Verificado en diciembre de 2026 con Rust 1.100.1, edición 2024, `cargo clippy --all-targets -- -D warnings` y `cargo test` (crates: `tempfile` 3.27.0, `zeroize` 1.9.2, `secrecy` 0.10.3, `subtle` 2.6.1; confirma las versiones actuales). Todos los bloques de abajo forman un único `lib.rs`; los marcados «fragmento» no se compilaron.

## Cabecera común

```rust
use std::{
    fmt,
    fs::File,
    io::{self, Read, Write},
    path::{Component, Path, PathBuf},
    process::{Command, Stdio},
};

use tempfile::NamedTempFile;
use zeroize::Zeroizing;
```

## Escritura atómica y unión segura de rutas

```rust
/// Atomic write: temp file in the SAME directory + fsync + rename.
pub fn write_atomic(path: &Path, data: &[u8]) -> io::Result<()> {
    let dir = path.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut tmp = NamedTempFile::new_in(dir)?;
    tmp.write_all(data)?;
    tmp.as_file().sync_all()?;
    // The temp file is 0600: keep the mode of the file being replaced, if any.
    if let Ok(meta) = std::fs::metadata(path) {
        tmp.as_file().set_permissions(meta.permissions())?;
    }
    tmp.persist(path).map_err(|e| e.error)?;
    #[cfg(unix)]
    File::open(dir)?.sync_all()?;
    Ok(())
}

/// Lexical check only: rejects `..`, roots and prefixes.
pub fn safe_join(base: &Path, rel: &Path) -> Option<PathBuf> {
    rel.components()
        .all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
        .then(|| base.join(rel))
}

/// Lexical check plus symlink check: canonicalize the parent (it must exist, else
/// `Err(NotFound)`), compare with the base, and reject a symlink as the last component.
pub fn safe_join_strict(base: &Path, rel: &Path) -> io::Result<Option<PathBuf>> {
    let Some(joined) = safe_join(base, rel) else { return Ok(None) };
    let base = base.canonicalize()?;
    let parent = joined.parent().unwrap_or(&base).canonicalize()?;
    if !parent.starts_with(&base) {
        return Ok(None);
    }
    match std::fs::symlink_metadata(&joined) {
        Ok(meta) if meta.file_type().is_symlink() => Ok(None),
        Ok(_) => Ok(Some(joined)),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(Some(joined)),
        Err(e) => Err(e),
    }
}
```

`safe_join` solo es léxico: un symlink dentro de `base` lo atraviesa. `safe_join_strict` canonicaliza el padre y compara, y rechaza un symlink en el último componente (`symlink_metadata`). Si el padre no existe devuelve `Err(NotFound)`, no `None`: crea los directorios antes o trata ese error. Sigue habiendo **TOCTOU** entre comprobar y abrir: si otro proceso puede escribir en la raíz, cambia el symlink entre ambos pasos. En ese caso usa `cap-std` (`Dir::open`) u `openat` con `O_NOFOLLOW`. El test `strict_catches_symlink` lo demuestra.

```rust
// ❌ Truncado en sitio, TOCTOU con `exists()` y ruta del usuario concatenada sin validar.
// Fragmento sin compilar: `dest`, `base`, `user_rel` y `data` son ilustrativos.
if !Path::new(&dest).exists() {
    std::fs::write(Path::new(base).join(user_rel), data).unwrap();
}

// ✅ Validar la ruta y escribir de forma atómica, con contexto en el error (anyhow).
let target = safe_join(base, rel).ok_or_else(|| anyhow::anyhow!("ruta fuera de la base"))?;
write_atomic(&target, data).with_context(|| format!("guardando {}", target.display()))?;
```

## Lectura hasta llenar el buffer

```rust
pub fn read_fill<R: Read>(r: &mut R, buf: &mut [u8]) -> io::Result<usize> {
    let mut total = 0;
    while total < buf.len() {
        match r.read(&mut buf[total..]) {
            Ok(0) => break,
            Ok(n) => total += n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(total)
}
```

## Subprocesos sin shell

```rust
pub fn git_log_grep(pattern: &str) -> io::Result<String> {
    let out = Command::new("git")
        .args(["log", "--oneline", "-n", "20"])
        .arg(format!("--grep={pattern}"))
        .arg("--")
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .stdin(Stdio::null())
        .output()?;
    if !out.status.success() {
        return Err(io::Error::other(format!(
            "git exited with {}: {}",
            out.status,
            String::from_utf8_lossy(&out.stderr).trim()
        )));
    }
    String::from_utf8(out.stdout).map_err(io::Error::other)
}

// Bad examples (compile, but show the defect in tests).
pub fn grep_bad(user_input: &str) -> io::Result<std::process::ExitStatus> {
    Command::new("sh").arg("-c").arg(format!("git log --grep {user_input}")).status()
}

pub fn grep_good(user_input: &str) -> io::Result<std::process::ExitStatus> {
    Command::new("git").arg("log").arg(format!("--grep={user_input}")).arg("--").status()
}
```

`grep_bad` ejecuta `touch` con la entrada `x; touch <ruta>` (el test `shell_injection_bad_vs_good` lo comprueba); `grep_good` la trata como patrón literal.

## Secretos

```rust
pub struct ApiToken(Zeroizing<String>);

impl ApiToken {
    pub fn from_env(var: &str) -> Option<Self> {
        std::env::var(var).ok().map(|v| Self(Zeroizing::new(v)))
    }

    pub fn expose(&self) -> &str {
        &self.0
    }

    /// Constant-time comparison.
    pub fn matches(&self, candidate: &[u8]) -> bool {
        use subtle::ConstantTimeEq;
        self.0.as_bytes().ct_eq(candidate).into()
    }
}

impl fmt::Debug for ApiToken {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("ApiToken(***)")
    }
}

pub mod with_secrecy {
    use secrecy::{ExposeSecret, SecretString};

    #[derive(Debug)]
    pub struct Credentials {
        pub api_key: SecretString,
    }

    #[must_use]
    pub fn has_key(c: &Credentials) -> bool {
        !c.api_key.expose_secret().is_empty()
    }
}

#[derive(Debug)]
pub struct BadToken(pub String);
```

`BadToken` filtra el valor en `{:?}`; `ApiToken` y `SecretString` no. Con `tracing`, añade `#[instrument(skip(token))]` (fragmento sin compilar).

## Tests que lo verifican

```rust
// Hostile: un byte por llamada, con un `Interrupted` entre medias.
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn atomic_replaces() {
        let d = tempfile::tempdir().unwrap();
        let p = d.path().join("state.json");
        write_atomic(&p, b"one").unwrap();
        write_atomic(&p, b"two").unwrap();
        assert_eq!(std::fs::read(&p).unwrap(), b"two");
        let n = std::fs::read_dir(d.path()).unwrap().count();
        assert_eq!(n, 1, "no temp files left");
    }

    #[cfg(unix)]
    #[test]
    fn atomic_keeps_mode() {
        use std::os::unix::fs::PermissionsExt;
        let d = tempfile::tempdir().unwrap();
        let p = d.path().join("f");
        std::fs::write(&p, b"a").unwrap();
        std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o644)).unwrap();
        write_atomic(&p, b"b").unwrap();
        assert_eq!(std::fs::metadata(&p).unwrap().permissions().mode() & 0o777, 0o644);
    }

    #[test]
    #[allow(clippy::join_absolute_paths)]
    fn join_replaces_base_when_absolute() {
        assert_eq!(Path::new("/var/data").join("/etc/shadow"), Path::new("/etc/shadow"));
        assert_eq!(Path::new("/var/data").join("../x"), Path::new("/var/data/../x"));
    }

    #[test]
    fn safe_join_rejects_escapes() {
        let b = Path::new("/var/data");
        assert!(safe_join(b, Path::new("../etc/passwd")).is_none());
        assert!(safe_join(b, Path::new("/etc/passwd")).is_none());
        assert!(safe_join(b, Path::new("a/b.txt")).is_some());
    }

    #[cfg(unix)]
    #[test]
    fn strict_catches_symlink() {
        let d = tempfile::tempdir().unwrap();
        let out = tempfile::tempdir().unwrap();
        std::os::unix::fs::symlink(out.path(), d.path().join("link")).unwrap();
        assert!(safe_join(d.path(), Path::new("link/f")).is_some(), "lexical check misses it");
        assert!(safe_join_strict(d.path(), Path::new("link/f")).unwrap().is_none());
        std::fs::create_dir(d.path().join("ok")).unwrap();
        assert!(safe_join_strict(d.path(), Path::new("ok/f")).unwrap().is_some());
        // final component is a symlink pointing outside the root
        let target = out.path().join("secret");
        std::fs::write(&target, b"x").unwrap();
        std::os::unix::fs::symlink(&target, d.path().join("ok/last")).unwrap();
        assert!(safe_join_strict(d.path(), Path::new("ok/last")).unwrap().is_none());
        // missing parent: Err(NotFound)
        let e = safe_join_strict(d.path(), Path::new("nope/f")).unwrap_err();
        assert_eq!(e.kind(), io::ErrorKind::NotFound);
    }

    #[test]
    fn git_grep_pattern_is_literal() {
        // a pattern that looks like an option stays a pattern
        let r = git_log_grep("--output=/tmp/should-not-exist-xyz");
        assert!(!Path::new("/tmp/should-not-exist-xyz").exists());
        let _ = r;
    }

    #[test]
    fn shell_injection_bad_vs_good() {
        let d = tempfile::tempdir().unwrap();
        let marker = d.path().join("pwned");
        let input = format!("x; touch {}", marker.display());
        let _ = grep_bad(&input);
        assert!(marker.exists(), "sh -c executed the injected command");
        std::fs::remove_file(&marker).unwrap();
        let _ = grep_good(&input);
        assert!(!marker.exists());
    }

    #[test]
    fn debug_does_not_leak() {
        let t = ApiToken(Zeroizing::new("s3cr3t".into()));
        assert_eq!(format!("{t:?}"), "ApiToken(***)");
        assert_eq!(t.expose(), "s3cr3t");
        assert!(t.matches(b"s3cr3t") && !t.matches(b"s3cr3x"));
        let c = with_secrecy::Credentials { api_key: "s3cr3t".into() };
        assert!(!format!("{c:?}").contains("s3cr3t"));
        assert!(with_secrecy::has_key(&c));
        assert!(format!("{:?}", BadToken("s3cr3t".into())).contains("s3cr3t"));
    }

    struct Hostile(u8, bool);
    impl Read for Hostile {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.1 = !self.1;
            if self.1 {
                return Err(io::ErrorKind::Interrupted.into());
            }
            if self.0 == 0 || buf.is_empty() { return Ok(0); }
            self.0 -= 1;
            buf[0] = 7;
            Ok(1)
        }
    }

    #[test]
    fn read_fill_survives() {
        let mut b = [0u8; 4];
        assert_eq!(read_fill(&mut Hostile(3, false), &mut b).unwrap(), 3);
    }
}
```

Nota: `join_absolute_paths` es un lint de clippy (warn por defecto) que avisa de `join` con ruta absoluta; el test lo silencia a propósito para mostrar el reemplazo de la base.
