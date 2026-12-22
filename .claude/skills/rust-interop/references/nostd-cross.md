# no_std, embebido y cross-compilation

Verificado en diciembre de 2026: `embedded-hal` 1.0.0, `embedded-hal-mock` 0.11.1, `heapless` 0.9.4, `embassy-executor` 0.10.0, `embassy-time` 0.5.2, `embassy-stm32` 0.6.0, `cortex-m-rt` 0.7.7, `defmt` 1.2.0, `panic-probe` 1.0.0, `probe-rs-tools` 0.32.0, `cargo-zigbuild` 0.25.1, `cross` 0.2.5 (crates.io, desactualizado). Confirma las versiones actuales.

## Niveles y biblioteca portable

Tres niveles: `core` (sin allocator ni SO: `Option`, `Result`, iteradores, `fmt`, atómicos, `core::error::Error` ≥1.81), `alloc` (`Vec`, `String`, `Box`, `Rc`/`Arc`; un binario necesita `#[global_allocator]`) y `std`. Un binario embebido es además `#![no_main]` y define `#[panic_handler]` (o importa `panic-halt`, `panic-probe`). El patrón de biblioteca portable está en [ejemplos.md](ejemplos.md).

- Dependencias con `default-features = false`; `alloc`/`std` se propagan por feature propia (`serde/std`, `serde/alloc`).
- Sin `std` no hay `HashMap` ni `println!`: usa `hashbrown`, `heapless::FnvIndexMap` o `BTreeMap`; `defmt` o `core::fmt::Write` sobre un UART.
- Prueba: `cargo check --no-default-features --target wasm32v1-none` (o `thumbv7em-none-eabihf`) y `cargo hack check --feature-powerset`. Comprobado: con una dependencia `memchr` con defaults, `wasm32v1-none` falla con `can't find crate for `std`` y `wasm32-unknown-unknown` compila sin avisar, porque ese target trae `std`; sin defaults pasan los dos. El target Cortex-M no estaba instalado.
- Errores: un `enum` simple, `Copy` si se puede; `thiserror` v2 con `std` desactivado; `anyhow` no va en firmware.

## heapless y embedded-hal

`heapless` ofrece `Vec<T, N>`, `String<N>`, colas y mapas de capacidad fija en pila o `static`; `push` devuelve `Err` al llenarse. `alloc` en embebido (`embedded-alloc`) solo con presupuesto de heap explícito. `embedded-hal` 1.0 define los traits (`I2c`, `SpiDevice`, `OutputPin`, `DelayNs`): escribe los drivers genéricos sobre el trait y pruébalos en el host con `embedded-hal-mock`. `embedded-hal-async` y `embedded-io` cubren async y flujos. Los PAC/HAL (`stm32`, `rp`, `nrf`, `esp-hal`) implementan esos traits.

Driver `#![no_std]` verificado (clippy `--all-targets -D warnings`, `cargo test`, y `cargo check --lib [--features alloc] --target wasm32v1-none`). Cargo.toml: `embedded-hal = "1"`, `heapless = "0.9.4"`, `[features] alloc = []`, dev `embedded-hal-mock = { version = "0.11.1", features = ["eh1"] }`.

```rust
#![no_std]
#![forbid(unsafe_code)]

#[cfg(feature = "alloc")] // solo si hay un allocator global en el binario final
extern crate alloc;

#[cfg(feature = "alloc")]
use alloc::vec::Vec;
use embedded_hal::i2c::I2c;
use heapless::Vec as HVec;

/// Dirección I2C de 7 bits del sensor.
pub const ADDR: u8 = 0x48;

/// Errores del driver, genéricos sobre el error del bus.
#[derive(Debug, PartialEq, Eq)]
pub enum Error<E> {
    /// Fallo del bus I2C.
    Bus(E),
    /// El sensor devolvió un valor fuera de rango.
    Rango(i16),
}

/// Sensor de temperatura de 16 bits (registro 0x00, big-endian, 1/128 °C).
pub struct Sensor<I> {
    bus: I,
}

impl<I: I2c> Sensor<I> {
    /// Toma posesión del bus.
    pub const fn new(bus: I) -> Self {
        Self { bus }
    }

    /// Lee la temperatura en centésimas de grado, sin usar `f32`.
    ///
    /// # Errors
    /// [`Error::Bus`] si falla la transacción; [`Error::Rango`] si excede ±150 °C.
    pub fn centi_grados(&mut self) -> Result<i32, Error<I::Error>> {
        let mut buf = [0u8; 2];
        self.bus.write_read(ADDR, &[0x00], &mut buf).map_err(Error::Bus)?;
        let raw = i16::from_be_bytes(buf);
        let centi = i32::from(raw) * 100 / 128;
        if !(-15_000..=15_000).contains(&centi) {
            return Err(Error::Rango(raw));
        }
        Ok(centi)
    }

    /// Devuelve el bus (útil para reutilizarlo o en tests).
    pub fn liberar(self) -> I {
        self.bus
    }
}

/// Cola de capacidad fija en la pila: sin allocator, sin sorpresas.
#[must_use]
pub fn ultimas_tres(lecturas: &[i32]) -> HVec<i32, 3> {
    let mut q: HVec<i32, 3> = HVec::new();
    for &l in lecturas.iter().rev().take(3).rev() {
        // `push` devuelve Err si está llena; no puede ocurrir por `take(3)`.
        let _ = q.push(l);
    }
    q
}

/// Con `alloc` disponible se puede usar `Vec`, pero cada uso es una decisión.
#[cfg(feature = "alloc")]
#[must_use]
pub fn duplicar(v: &[i32]) -> Vec<i32> {
    v.iter().chain(v).copied().collect()
}

#[cfg(test)]
mod tests {
    extern crate std;
    use super::*;
    use embedded_hal_mock::eh1::i2c::{Mock, Transaction};

    #[test]
    fn lee_temperatura() {
        // 0x0C80 = 3200 -> 3200/128 = 25.00 °C
        let esperado = [Transaction::write_read(ADDR, [0x00].into(), [0x0C, 0x80].into())];
        let mut s = Sensor::new(Mock::new(&esperado));
        assert_eq!(s.centi_grados(), Ok(2500));
        s.liberar().done();
    }

    #[test]
    fn cola_fija() {
        assert_eq!(ultimas_tres(&[1, 2, 3, 4]).as_slice(), &[2, 3, 4]);
    }
}
```

## Embassy y firmware

`embassy-executor` es un executor async cooperativo sin heap ni RTOS: las tareas son máquinas de estado `Future` estáticas. Features típicas: `platform-cortex-m`, `executor-thread`. Frente a un RTOS: menor consumo y concurrencia sin hilos ni mutex bloqueantes. RTIC es la alternativa por prioridades de interrupción; para bare-metal sin concurrencia, `cortex-m-rt` más `critical-section`. Carga y depuración: `probe-rs run --chip <chip>` como `runner`; logging con `defmt` y `defmt-rtt` (el firmware envía un índice y los argumentos; el host reconstruye el texto desde el ELF).

Targets habituales (Tier 2 sin `std`, `rustup target add`): `thumbv6m-none-eabi` (M0/M0+, RP2040), `thumbv7em-none-eabihf` (M4F/M7), `thumbv8m.main-none-eabihf` (M33, RP2350), `riscv32imc-unknown-none-elf` (ESP32-C3, con `esp-hal`), `riscv32imac-unknown-none-elf` (ESP32-C6/H2), `xtensa` (ESP32/S3, toolchain de `espup`). `-Zbuild-std` **[nightly]** solo para Tier 3.

`unsafe` es inevitable (registros, interrupciones): `// SAFETY:` en cada bloque. En 2024, `static mut` referenciado es error: `critical_section::Mutex<RefCell<…>>`, atómicos o `StaticCell`.

Ejemplo de estructura, **no compilado** (exige el target `thumbv7em-none-eabihf` y un chip; sin verificar). En embassy-executor 0.10 una función `#[task]` devuelve `Result<SpawnToken<_>, SpawnError>` y se lanza con `spawner.spawn(token)`; `must_spawn` (0.9) ya no existe.

```rust
#![no_std]
#![no_main]

use embassy_executor::Spawner;
use embassy_stm32::gpio::{Level, Output, Speed};
use embassy_time::Timer;
use {defmt_rtt as _, panic_probe as _};

#[embassy_executor::task]
async fn blink(mut led: Output<'static>) {
    loop {
        led.set_high();
        Timer::after_millis(150).await;   // cede el control
        led.set_low();
        Timer::after_millis(150).await;
    }
}

#[embassy_executor::main]
async fn main(spawner: Spawner) {
    let p = embassy_stm32::init(Default::default());
    let led = Output::new(p.PB7, Level::Low, Speed::Low);
    spawner.spawn(blink(led).unwrap());
}
```

`.cargo/config.toml` (sin ejecutar):

```toml
[build]
target = "thumbv7em-none-eabihf"          # cambia según el chip

[target.thumbv7em-none-eabihf]
runner = "probe-rs run --chip STM32F411RETx"   # `probe-rs chip list` para el nombre exacto
rustflags = ["-C", "link-arg=-Tlink.x", "-C", "link-arg=-Tdefmt.x"]

[env]
DEFMT_LOG = "info"
```

## Cross-compilation

Tres capas independientes: el **target** (`rustup target add <triple>` instala `core`/`std` precompilada), el **linker** y las **bibliotecas C** del destino. Cargo solo orquesta: casi todos los fallos son de linker o de C. Opciones por orden de preferencia:

1. **`cargo-zigbuild`**: `zig cc` como linker con sysroots de glibc/musl; `--target aarch64-unknown-linux-gnu.2.17` fija el glibc mínimo. Defecto para Linux/macOS desde cualquier host, sin Docker. Requiere `zig` en el PATH (`mise use zig`).
2. **`musl`** (`x86_64-unknown-linux-musl`, `aarch64-unknown-linux-musl`): binarios estáticos para `FROM scratch`. El asignador de musl es lento con muchos hilos: `mimalloc` o `tikv-jemallocator` si importa.
3. **`cross`**: el paquete de crates.io (0.2.5) está desactualizado; instálalo desde git (`cargo install cross --git https://github.com/cross-rs/cross`). Solo si hay muchas dependencias C ya empaquetadas en sus imágenes Docker/Podman, o tests en QEMU.
4. **Linker nativo** (`gcc-aarch64-linux-gnu`): para un único target.
5. **Runner nativo en CI** (macOS-arm64, windows-latest, ubuntu-24.04-arm): lo más fiable para macOS y Windows (`link.exe`, SDK de Apple no redistribuible).

```toml
# .cargo/config.toml: linker nativo y tests bajo QEMU
[target.aarch64-unknown-linux-gnu]
linker = "aarch64-linux-gnu-gcc"
runner = "qemu-aarch64 -L /usr/aarch64-linux-gnu"
```

```sh
rustup target add aarch64-unknown-linux-musl wasm32v1-none wasm32-wasip2 thumbv7em-none-eabihf
cargo zigbuild --release --locked --target aarch64-unknown-linux-gnu.2.17   # glibc mínimo 2.17
cargo zigbuild --release --locked --target x86_64-unknown-linux-musl        # estático
cargo check --no-default-features --target wasm32v1-none                    # ¿filtra std? (verificado)
```

Variables: `CARGO_BUILD_TARGET`, `CARGO_TARGET_<TRIPLE>_LINKER`, `CC_<triple>` y `AR_<triple>` (los respeta `cc`), `PKG_CONFIG_SYSROOT_DIR` y `PKG_CONFIG_ALLOW_CROSS=1` para `-sys` crates. Usa `rustls` en vez de `openssl` cuando puedas. En `build.rs`, `CARGO_CFG_TARGET_*` describe el destino; `cfg!(target_os)` describe el host (comprobado con `--target wasm32-unknown-unknown`: `cfg!(target_os = "linux")` daba `true`, `CARGO_CFG_TARGET_OS` daba `unknown`). Si los build scripts o proc-macros ralentizan, `[profile.release.build-override]` separa host y target.

Distribución de CLIs: matriz de CI con `x86_64-unknown-linux-musl`, `aarch64-unknown-linux-musl`, `aarch64-apple-darwin`, `x86_64-apple-darwin` y `x86_64-pc-windows-msvc`, con checksums firmados adjuntos a la release (`cargo-dist`, `cargo-zigbuild`, `taiki-e/upload-rust-binary-action`).
