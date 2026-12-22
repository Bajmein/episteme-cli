# Ejemplos: pattern matching y macros declarativas

Verificados con Rust 1.100, edición 2024, `cargo clippy --all-targets -- -D warnings` y `cargo test` en diciembre de 2026. `if let` guard exige ≥1.95; let chains, ≥1.88 y edición 2024. Los ❌ compilan o fallan como dice el comentario.

## Pattern matching

```rust
pub enum Command<'a> {
    Quit,
    Move { dx: i32, dy: i32 },
    Say(&'a str),
    List(Vec<u32>),
}

// let-else (≥1.65): camino feliz sin sangría; el else diverge.
pub fn parse_port(s: &str) -> Result<u16, String> {
    let Some((host, port)) = s.rsplit_once(':') else {
        return Err(format!("missing ':' in {s:?}"));
    };
    let Ok(p) = port.parse::<u16>() else {
        return Err(format!("bad port for {host}"));
    };
    Ok(p)
}

pub fn describe(c: &Command<'_>) -> String {
    match c {
        Command::Quit => "quit".into(),
        Command::Move { dx: 0, dy: 0 } => "still".into(),
        Command::Move { dx, dy } if dx == dy => format!("diagonal {dx}"),
        Command::Move { .. } => "move".into(),
        // if let guard (≥1.95)
        Command::Say(t) if let Some(rest) = t.strip_prefix("/me ") => format!("action: {rest}"),
        Command::Say(t) => format!("says {t}"),
        Command::List(v) => match v.as_slice() {
            [] => "empty".into(),
            [one] => format!("one: {one}"),
            [first, .., last] => format!("{first}..{last}"),
        },
    }
}

pub fn class(age: u8) -> &'static str {
    match age {
        0..=12 => "child",
        n @ 18..=64 if n % 10 == 0 => "round adult",
        13..=64 => "teen or adult",
        65.. => "senior",
    }
}

// let chains (≥1.88, solo edición 2024): enlaza y filtra en una condición.
pub fn first_over(events: &[(String, Option<u32>)], min: u32) -> Option<&str> {
    if let [(name, value), ..] = events
        && let Some(v) = *value
        && v >= min
    {
        return Some(name);
    }
    None
}

// Edición 2024: sin `ref`/`mut`/`&` explícitos si el modo por defecto ya presta.
pub fn len_of(o: &Option<String>) -> usize {
    match o {
        Some(s) => s.len(),
        None => 0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn patterns() {
        assert_eq!(parse_port("h:80"), Ok(80));
        assert!(parse_port("h").is_err());
        assert_eq!(describe(&Command::Say("/me waves")), "action: waves");
        assert_eq!(describe(&Command::Move { dx: 2, dy: 2 }), "diagonal 2");
        assert_eq!(describe(&Command::List(vec![1, 2, 3])), "1..3");
        assert_eq!(describe(&Command::Quit), "quit");
        assert_eq!(class(30), "round adult");
        assert_eq!(class(70), "senior");
        assert_eq!(first_over(&[("a".into(), Some(5))], 3), Some("a"));
        assert_eq!(first_over(&[], 3), None);
        assert_eq!(len_of(&Some("ab".into())), 2);
        assert!(matches!(Some(5), Some(n) if n > 3));
    }
}
```

```rust
// ❌ Anti-patrón: `if let` anidados; con let chains (2024) clippy::collapsible_if avisa.
pub fn nested(o: Option<u32>) -> u32 {
    if let Some(x) = o {
        if x > 3 {
            return x;
        }
    }
    0
}
```

```rust
// ✅ Una condición encadenada.
pub fn chained(o: Option<u32>) -> u32 {
    if let Some(x) = o
        && x > 3
    {
        return x;
    }
    0
}
```

## Macros declarativas

```rust
// Evaluación única, coma final opcional, rutas absolutas y `$crate`.
#[macro_export]
macro_rules! max_zero {
    ($x:expr $(,)?) => {{
        let value = $x;
        if value > 0 { value } else { 0 }
    }};
}

#[macro_export]
macro_rules! map {
    ($($k:expr => $v:expr),* $(,)?) => {{
        let mut m = ::std::collections::BTreeMap::new();
        $( m.insert($k, $v); )*
        m
    }};
}

#[macro_export]
macro_rules! double {
    ($x:expr) => {
        $crate::twice_helper($x)
    };
}

// (en la raíz del crate, para que `$crate::twice_helper` resuelva)
pub fn twice_helper(x: u32) -> u32 {
    x * 2
}

// `impl` repetido por tipos sin trait que los unifique.
macro_rules! newtype_id {
    ($($name:ident => $inner:ty),+ $(,)?) => {
        $(
            #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
            pub struct $name(pub $inner);

            impl From<$inner> for $name {
                fn from(v: $inner) -> Self { Self(v) }
            }
        )+
    };
}

newtype_id! { UserId => u64, OrderId => u64 }

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn macros() {
        let mut calls = 0;
        let mut next = || { calls += 1; 5 };
        assert_eq!(max_zero!(next(),), 5);
        assert_eq!(calls, 1); // una sola evaluación
        assert_eq!(map! { 1 => "a", 2 => "b", }.len(), 2);
        assert_eq!(double!(4), 8);
        assert_eq!(UserId::from(3), UserId(3));
        assert_eq!(OrderId(1).0, 1);
    }
}
```

```rust
// ❌ `$x` aparece dos veces: la expresión del llamador se evalúa dos veces.
macro_rules! bad_max_zero {
    ($x:expr) => {
        if $x > 0 { $x } else { 0 }
    };
}

#[cfg(test)]
mod tests {
    #[test]
    fn evaluates_twice() {
        let mut calls = 0;
        let mut next = || { calls += 1; 5 };
        assert_eq!(bad_max_zero!(next()), 5);
        assert_eq!(calls, 2); // el defecto: dos efectos
    }
}
```

