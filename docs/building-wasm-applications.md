# Building High-Performance WASM Applications: A Practical Guide

This guide provides hands-on examples and best practices for building WebAssembly applications in Rust, based on patterns from the maia-wasm implementation.

## Table of Contents

1. [Project Setup](#project-setup)
2. [WebGL2 Rendering](#webgl2-rendering)
3. [Real-time Data Processing](#real-time-data-processing)
4. [Custom UI Framework Patterns](#custom-ui-framework-patterns)
5. [Gesture Recognition](#gesture-recognition)
6. [Performance Optimization](#performance-optimization)
7. [Testing & Debugging](#testing--debugging)

---

## Project Setup

### Initial Project Structure

```bash
cargo new --lib my-wasm-app
cd my-wasm-app
```

### Cargo.toml Configuration

```toml
[package]
name = "my-wasm-app"
version = "0.1.0"
edition = "2021"

[lib]
crate-type = ["cdylib", "lib"]

[dependencies]
wasm-bindgen = "0.2"
wasm-bindgen-futures = "0.4"
js-sys = "0.3"
console_error_panic_hook = "0.1"
serde = { version = "1.0", features = ["derive"] }
serde_json = "1.0"

[dependencies.web-sys]
version = "0.3"
features = [
  "Window",
  "Document",
  "HtmlCanvasElement",
  "WebGl2RenderingContext",
  "WebGlProgram",
  "WebGlShader",
  "WebGlTexture",
  "WebGlBuffer",
  "WebGlVertexArrayObject",
  "WebGlUniformLocation",
  "Performance",
  "console",
]

[profile.release]
codegen-units = 1
lto = true
opt-level = "z"  # Optimize for size
```

### Build Script

Create `.cargo/config.toml`:

```toml
[build]
target = "wasm32-unknown-unknown"
```

Create `build.sh`:

```bash
#!/bin/bash
set -e

# Development build
dev() {
    wasm-pack build --target web --dev
}

# Production build
prod() {
    wasm-pack build --target web --release
    
    # Optional: Further optimize with wasm-opt
    if command -v wasm-opt &> /dev/null; then
        wasm-opt -Oz -o pkg/optimized.wasm pkg/my_wasm_app_bg.wasm
        mv pkg/optimized.wasm pkg/my_wasm_app_bg.wasm
    fi
}

# Watch mode (requires cargo-watch)
watch() {
    cargo watch -i pkg -s "wasm-pack build --target web --dev"
}

case "$1" in
    dev) dev ;;
    prod) prod ;;
    watch) watch ;;
    *) echo "Usage: $0 {dev|prod|watch}"; exit 1 ;;
esac
```

### HTML Template

Create `index.html`:

```html
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>WASM App</title>
    <style>
        body { margin: 0; padding: 0; overflow: hidden; }
        canvas { display: block; width: 100vw; height: 100vh; }
    </style>
</head>
<body>
    <canvas id="canvas"></canvas>
    <script type="module">
        import init, { start_app } from './pkg/my_wasm_app.js';
        
        async function run() {
            await init();
            start_app();
        }
        
        run().catch(console.error);
    </script>
</body>
</html>
```

### Development Server

```bash
# Simple HTTP server
python3 -m http.server 8000

# Or use a more feature-rich server
npm install -g live-server
live-server --port=8000
```

---

## WebGL2 Rendering

### Basic WebGL2 Setup

**`src/lib.rs`:**

```rust
use wasm_bindgen::prelude::*;
use web_sys::{HtmlCanvasElement, WebGl2RenderingContext};

#[wasm_bindgen(start)]
pub fn init_panic_hook() {
    console_error_panic_hook::set_once();
}

#[wasm_bindgen]
pub fn start_app() -> Result<(), JsValue> {
    let window = web_sys::window().unwrap();
    let document = window.document().unwrap();
    let canvas = document
        .get_element_by_id("canvas")
        .unwrap()
        .dyn_into::<HtmlCanvasElement>()?;
    
    let gl = canvas
        .get_context("webgl2")?
        .unwrap()
        .dyn_into::<WebGl2RenderingContext>()?;
    
    // Set canvas size to match display size
    let width = canvas.client_width() as u32;
    let height = canvas.client_height() as u32;
    canvas.set_width(width);
    canvas.set_height(height);
    gl.viewport(0, 0, width as i32, height as i32);
    
    // Clear to blue
    gl.clear_color(0.0, 0.0, 0.5, 1.0);
    gl.clear(WebGl2RenderingContext::COLOR_BUFFER_BIT);
    
    Ok(())
}
```

### Shader Compilation Pattern

**`src/shader.rs`:**

```rust
use web_sys::{WebGl2RenderingContext, WebGlProgram, WebGlShader};
use wasm_bindgen::JsValue;

pub struct Shader {
    pub program: WebGlProgram,
}

impl Shader {
    pub fn new(
        gl: &WebGl2RenderingContext,
        vertex_source: &str,
        fragment_source: &str,
    ) -> Result<Self, JsValue> {
        let vert_shader = Self::compile_shader(
            gl,
            WebGl2RenderingContext::VERTEX_SHADER,
            vertex_source,
        )?;
        let frag_shader = Self::compile_shader(
            gl,
            WebGl2RenderingContext::FRAGMENT_SHADER,
            fragment_source,
        )?;
        
        let program = Self::link_program(gl, &vert_shader, &frag_shader)?;
        
        Ok(Shader { program })
    }
    
    fn compile_shader(
        gl: &WebGl2RenderingContext,
        shader_type: u32,
        source: &str,
    ) -> Result<WebGlShader, JsValue> {
        let shader = gl
            .create_shader(shader_type)
            .ok_or("Failed to create shader")?;
        
        gl.shader_source(&shader, source);
        gl.compile_shader(&shader);
        
        if gl
            .get_shader_parameter(&shader, WebGl2RenderingContext::COMPILE_STATUS)
            .as_bool()
            .unwrap_or(false)
        {
            Ok(shader)
        } else {
            let log = gl
                .get_shader_info_log(&shader)
                .unwrap_or_else(|| String::from("Unknown error"));
            Err(JsValue::from_str(&format!("Shader compile error: {}", log)))
        }
    }
    
    fn link_program(
        gl: &WebGl2RenderingContext,
        vert_shader: &WebGlShader,
        frag_shader: &WebGlShader,
    ) -> Result<WebGlProgram, JsValue> {
        let program = gl
            .create_program()
            .ok_or("Failed to create program")?;
        
        gl.attach_shader(&program, vert_shader);
        gl.attach_shader(&program, frag_shader);
        gl.link_program(&program);
        
        if gl
            .get_program_parameter(&program, WebGl2RenderingContext::LINK_STATUS)
            .as_bool()
            .unwrap_or(false)
        {
            Ok(program)
        } else {
            let log = gl
                .get_program_info_log(&program)
                .unwrap_or_else(|| String::from("Unknown error"));
            Err(JsValue::from_str(&format!("Program link error: {}", log)))
        }
    }
}
```

### Texture Management

**`src/texture.rs`:**

```rust
use web_sys::{WebGl2RenderingContext, WebGlTexture};
use wasm_bindgen::JsValue;

pub struct Texture {
    texture: WebGlTexture,
}

impl Texture {
    pub fn from_float_array(
        gl: &WebGl2RenderingContext,
        data: &[f32],
        width: i32,
        height: i32,
    ) -> Result<Self, JsValue> {
        let texture = gl
            .create_texture()
            .ok_or("Failed to create texture")?;
        
        gl.bind_texture(WebGl2RenderingContext::TEXTURE_2D, Some(&texture));
        
        // Upload data
        unsafe {
            let float_array = js_sys::Float32Array::view(data);
            gl.tex_image_2d_with_i32_and_i32_and_i32_and_format_and_type_and_opt_array_buffer_view(
                WebGl2RenderingContext::TEXTURE_2D,
                0,  // level
                WebGl2RenderingContext::R32F as i32,  // internal format
                width,
                height,
                0,  // border
                WebGl2RenderingContext::RED,  // format
                WebGl2RenderingContext::FLOAT,  // type
                Some(&float_array),
            )?;
        }
        
        // Set texture parameters
        gl.tex_parameteri(
            WebGl2RenderingContext::TEXTURE_2D,
            WebGl2RenderingContext::TEXTURE_MIN_FILTER,
            WebGl2RenderingContext::LINEAR as i32,
        );
        gl.tex_parameteri(
            WebGl2RenderingContext::TEXTURE_2D,
            WebGl2RenderingContext::TEXTURE_MAG_FILTER,
            WebGl2RenderingContext::LINEAR as i32,
        );
        gl.tex_parameteri(
            WebGl2RenderingContext::TEXTURE_2D,
            WebGl2RenderingContext::TEXTURE_WRAP_S,
            WebGl2RenderingContext::CLAMP_TO_EDGE as i32,
        );
        gl.tex_parameteri(
            WebGl2RenderingContext::TEXTURE_2D,
            WebGl2RenderingContext::TEXTURE_WRAP_T,
            WebGl2RenderingContext::CLAMP_TO_EDGE as i32,
        );
        
        Ok(Texture { texture })
    }
    
    pub fn update_subimage(
        &self,
        gl: &WebGl2RenderingContext,
        data: &[f32],
        x_offset: i32,
        y_offset: i32,
        width: i32,
        height: i32,
    ) -> Result<(), JsValue> {
        gl.bind_texture(WebGl2RenderingContext::TEXTURE_2D, Some(&self.texture));
        
        unsafe {
            let float_array = js_sys::Float32Array::view(data);
            gl.tex_sub_image_2d_with_i32_and_i32_and_u32_and_type_and_opt_array_buffer_view(
                WebGl2RenderingContext::TEXTURE_2D,
                0,
                x_offset,
                y_offset,
                width,
                height,
                WebGl2RenderingContext::RED,
                WebGl2RenderingContext::FLOAT,
                Some(&float_array),
            )?;
        }
        
        Ok(())
    }
    
    pub fn bind(&self, gl: &WebGl2RenderingContext, unit: u32) {
        gl.active_texture(WebGl2RenderingContext::TEXTURE0 + unit);
        gl.bind_texture(WebGl2RenderingContext::TEXTURE_2D, Some(&self.texture));
    }
}
```

### Render Loop with requestAnimationFrame

**`src/lib.rs` (continued):**

```rust
use std::cell::RefCell;
use std::rc::Rc;
use wasm_bindgen::closure::Closure;

fn setup_render_loop(gl: WebGl2RenderingContext) {
    let gl = Rc::new(gl);
    
    let f = Rc::new(RefCell::new(None));
    let g = f.clone();
    
    *g.borrow_mut() = Some(Closure::new(move |timestamp: f32| {
        render_frame(&gl, timestamp);
        
        // Schedule next frame
        request_animation_frame(f.borrow().as_ref().unwrap());
    }));
    
    // Start render loop
    request_animation_frame(g.borrow().as_ref().unwrap());
}

fn render_frame(gl: &WebGl2RenderingContext, timestamp: f32) {
    // Clear
    gl.clear_color(0.0, 0.0, 0.0, 1.0);
    gl.clear(WebGl2RenderingContext::COLOR_BUFFER_BIT);
    
    // Draw calls here...
    // gl.use_program(Some(&shader.program));
    // gl.draw_arrays(...);
}

fn request_animation_frame(f: &Closure<dyn FnMut(f32)>) {
    web_sys::window()
        .unwrap()
        .request_animation_frame(f.as_ref().unchecked_ref())
        .unwrap();
}
```

---

## Real-time Data Processing

### WebSocket Integration

**`src/websocket.rs`:**

```rust
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use web_sys::{MessageEvent, WebSocket};
use std::rc::Rc;
use std::cell::RefCell;

pub struct DataStream {
    ws: WebSocket,
    _onmessage: Closure<dyn FnMut(MessageEvent)>,
}

impl DataStream {
    pub fn connect<F>(url: &str, mut on_data: F) -> Result<Self, JsValue>
    where
        F: FnMut(&[f32]) + 'static,
    {
        let ws = WebSocket::new(url)?;
        ws.set_binary_type(web_sys::BinaryType::Arraybuffer);
        
        let onmessage = Closure::new(move |event: MessageEvent| {
            if let Ok(buffer) = event.data().dyn_into::<js_sys::ArrayBuffer>() {
                let array = js_sys::Float32Array::new(&buffer);
                let vec = array.to_vec();
                on_data(&vec);
            }
        });
        
        ws.set_onmessage(Some(onmessage.as_ref().unchecked_ref()));
        
        Ok(DataStream {
            ws,
            _onmessage: onmessage,
        })
    }
}
```

**Usage:**

```rust
let stream = DataStream::connect("ws://localhost:8080/data", |samples| {
    // Process samples
    for sample in samples {
        // ...
    }
})?;
```

### Circular Buffer for Streaming Data

**`src/circular_buffer.rs`:**

```rust
pub struct CircularBuffer<T> {
    buffer: Vec<T>,
    write_idx: usize,
    capacity: usize,
}

impl<T: Default + Clone> CircularBuffer<T> {
    pub fn new(capacity: usize) -> Self {
        CircularBuffer {
            buffer: vec![T::default(); capacity],
            write_idx: 0,
            capacity,
        }
    }
    
    pub fn write(&mut self, data: &[T]) {
        for item in data {
            self.buffer[self.write_idx] = item.clone();
            self.write_idx = (self.write_idx + 1) % self.capacity;
        }
    }
    
    pub fn get_line(&self, offset: usize) -> &[T] {
        let start = (self.write_idx + offset) % self.capacity;
        let end = (start + self.capacity).min(self.buffer.len());
        &self.buffer[start..end]
    }
    
    pub fn as_slice(&self) -> &[T] {
        &self.buffer
    }
}
```

### Signal Processing Example

**`src/dsp.rs`:**

```rust
use std::f32::consts::PI;

pub struct FFT {
    size: usize,
    window: Vec<f32>,
}

impl FFT {
    pub fn new(size: usize) -> Self {
        // Hann window
        let window = (0..size)
            .map(|i| {
                let x = i as f32 / (size - 1) as f32;
                0.5 * (1.0 - (2.0 * PI * x).cos())
            })
            .collect();
        
        FFT { size, window }
    }
    
    pub fn apply_window(&self, samples: &mut [f32]) {
        for (sample, window) in samples.iter_mut().zip(&self.window) {
            *sample *= window;
        }
    }
    
    pub fn to_power_db(&self, fft_output: &[f32]) -> Vec<f32> {
        fft_output
            .chunks(2)  // Complex pairs (real, imag)
            .map(|pair| {
                let real = pair[0];
                let imag = pair[1];
                let power = real * real + imag * imag;
                10.0 * power.log10()
            })
            .collect()
    }
}
```

---

## Custom UI Framework Patterns

### Type-Safe DOM Element Wrappers

**`src/ui/input.rs`:**

```rust
use web_sys::HtmlInputElement;
use std::str::FromStr;
use std::fmt::Display;

pub struct TypedInput<T> {
    element: HtmlInputElement,
    _phantom: std::marker::PhantomData<T>,
}

impl<T> TypedInput<T>
where
    T: FromStr + Display,
{
    pub fn new(element: HtmlInputElement) -> Self {
        TypedInput {
            element,
            _phantom: std::marker::PhantomData,
        }
    }
    
    pub fn get(&self) -> Option<T> {
        self.element.value().parse().ok()
    }
    
    pub fn set(&self, value: &T) {
        self.element.set_value(&value.to_string());
    }
    
    pub fn set_onchange<F>(&self, callback: F)
    where
        F: FnMut() + 'static,
    {
        let closure = Closure::wrap(Box::new(callback) as Box<dyn FnMut()>);
        self.element
            .set_onchange(Some(closure.into_js_value().unchecked_ref()));
    }
}
```

**Usage:**

```rust
let element = document
    .get_element_by_id("frequency")
    .unwrap()
    .dyn_into::<HtmlInputElement>()?;

let input = TypedInput::<f64>::new(element);

// Type-safe get/set
input.set(&100.5);
if let Some(value) = input.get() {
    println!("Frequency: {} MHz", value);
}

// Event handler
input.set_onchange(|| {
    web_sys::console::log_1(&"Value changed!".into());
});
```

### Macro for Element Binding

**`src/ui/macros.rs`:**

```rust
macro_rules! bind_elements {
    ($document:expr, {
        $($id:ident: $type:ty),* $(,)?
    }) => {
        {
            use wasm_bindgen::JsCast;
            
            struct Elements {
                $($id: $type,)*
            }
            
            Elements {
                $(
                    $id: $document
                        .get_element_by_id(stringify!($id))
                        .expect(&format!("Element #{} not found", stringify!($id)))
                        .dyn_into::<$type>()
                        .expect(&format!("Element #{} has wrong type", stringify!($id))),
                )*
            }
        }
    };
}
```

**Usage:**

```rust
use web_sys::{HtmlInputElement, HtmlButtonElement};

let elements = bind_elements!(document, {
    frequency_input: HtmlInputElement,
    gain_input: HtmlInputElement,
    start_button: HtmlButtonElement,
});

elements.start_button.set_onclick(Some(...));
```

### RESTful API Client Pattern

**`src/api.rs`:**

```rust
use wasm_bindgen::JsValue;
use wasm_bindgen_futures::JsFuture;
use web_sys::{Request, RequestInit, RequestMode, Response};
use serde::{Deserialize, Serialize};

pub struct ApiClient {
    base_url: String,
}

impl ApiClient {
    pub fn new(base_url: String) -> Self {
        ApiClient { base_url }
    }
    
    pub async fn get<T>(&self, endpoint: &str) -> Result<T, JsValue>
    where
        T: for<'de> Deserialize<'de>,
    {
        let url = format!("{}{}", self.base_url, endpoint);
        
        let mut opts = RequestInit::new();
        opts.method("GET");
        opts.mode(RequestMode::Cors);
        
        let request = Request::new_with_str_and_init(&url, &opts)?;
        
        let window = web_sys::window().unwrap();
        let resp_value = JsFuture::from(window.fetch_with_request(&request)).await?;
        let resp: Response = resp_value.dyn_into()?;
        
        let json = JsFuture::from(resp.json()?).await?;
        let json_str = js_sys::JSON::stringify(&json)?
            .as_string()
            .unwrap();
        
        serde_json::from_str(&json_str)
            .map_err(|e| JsValue::from_str(&e.to_string()))
    }
    
    pub async fn patch<T, R>(&self, endpoint: &str, body: &T) -> Result<R, JsValue>
    where
        T: Serialize,
        R: for<'de> Deserialize<'de>,
    {
        let url = format!("{}{}", self.base_url, endpoint);
        let body_str = serde_json::to_string(body)
            .map_err(|e| JsValue::from_str(&e.to_string()))?;
        
        let mut opts = RequestInit::new();
        opts.method("PATCH");
        opts.mode(RequestMode::Cors);
        opts.body(Some(&JsValue::from_str(&body_str)));
        
        let request = Request::new_with_str_and_init(&url, &opts)?;
        request.headers().set("Content-Type", "application/json")?;
        
        let window = web_sys::window().unwrap();
        let resp_value = JsFuture::from(window.fetch_with_request(&request)).await?;
        let resp: Response = resp_value.dyn_into()?;
        
        let json = JsFuture::from(resp.json()?).await?;
        let json_str = js_sys::JSON::stringify(&json)?
            .as_string()
            .unwrap();
        
        serde_json::from_str(&json_str)
            .map_err(|e| JsValue::from_str(&e.to_string()))
    }
}
```

**Usage:**

```rust
#[derive(Serialize, Deserialize)]
struct Config {
    frequency: u64,
    gain: f32,
}

let client = ApiClient::new("/api".to_string());

// GET request
let config: Config = client.get("/config").await?;

// PATCH request
let update = Config { frequency: 100_000_000, gain: 20.0 };
let response: Config = client.patch("/config", &update).await?;
```

---

## Gesture Recognition

### Multi-Touch Pointer Tracking

**`src/gestures.rs`:**

```rust
use web_sys::PointerEvent;
use std::collections::HashMap;

#[derive(Clone, Copy)]
struct PointerState {
    x: i32,
    y: i32,
    timestamp: f64,
}

pub struct PointerTracker {
    pointers: HashMap<i32, PointerState>,
}

#[derive(Debug)]
pub enum Gesture {
    Drag { dx: i32, dy: i32 },
    Pinch { scale: f32, center_x: i32, center_y: i32 },
}

impl PointerTracker {
    pub fn new() -> Self {
        PointerTracker {
            pointers: HashMap::new(),
        }
    }
    
    pub fn on_pointer_down(&mut self, event: &PointerEvent) {
        self.pointers.insert(
            event.pointer_id(),
            PointerState {
                x: event.client_x(),
                y: event.client_y(),
                timestamp: event.time_stamp(),
            },
        );
    }
    
    pub fn on_pointer_up(&mut self, event: &PointerEvent) {
        self.pointers.remove(&event.pointer_id());
    }
    
    pub fn on_pointer_move(&mut self, event: &PointerEvent) -> Option<Gesture> {
        let pointer_id = event.pointer_id();
        let old_state = self.pointers.get(&pointer_id)?;
        
        let new_state = PointerState {
            x: event.client_x(),
            y: event.client_y(),
            timestamp: event.time_stamp(),
        };
        
        let gesture = if self.pointers.len() == 1 {
            // Single pointer drag
            Some(Gesture::Drag {
                dx: new_state.x - old_state.x,
                dy: new_state.y - old_state.y,
            })
        } else if self.pointers.len() == 2 {
            // Two-finger pinch
            self.detect_pinch(&new_state)
        } else {
            None
        };
        
        self.pointers.insert(pointer_id, new_state);
        gesture
    }
    
    fn detect_pinch(&self, new_state: &PointerState) -> Option<Gesture> {
        // Get the two pointer states
        let states: Vec<_> = self.pointers.values().collect();
        if states.len() != 2 {
            return None;
        }
        
        let p1 = states[0];
        let p2 = states[1];
        
        // Calculate old distance
        let old_dx = (p2.x - p1.x) as f32;
        let old_dy = (p2.y - p1.y) as f32;
        let old_distance = (old_dx * old_dx + old_dy * old_dy).sqrt();
        
        // Calculate new distance (one pointer has new_state)
        let new_dx = (new_state.x - p1.x) as f32;
        let new_dy = (new_state.y - p1.y) as f32;
        let new_distance = (new_dx * new_dx + new_dy * new_dy).sqrt();
        
        let scale = new_distance / old_distance;
        
        Some(Gesture::Pinch {
            scale,
            center_x: (p1.x + new_state.x) / 2,
            center_y: (p1.y + new_state.y) / 2,
        })
    }
}
```

**Usage:**

```rust
let tracker = Rc::new(RefCell::new(PointerTracker::new()));

// Set up event listeners
let tracker_clone = tracker.clone();
let onpointerdown = Closure::new(move |event: PointerEvent| {
    tracker_clone.borrow_mut().on_pointer_down(&event);
});

let tracker_clone = tracker.clone();
let onpointermove = Closure::new(move |event: PointerEvent| {
    if let Some(gesture) = tracker_clone.borrow_mut().on_pointer_move(&event) {
        match gesture {
            Gesture::Drag { dx, dy } => {
                // Handle drag
            }
            Gesture::Pinch { scale, .. } => {
                // Handle pinch zoom
            }
        }
    }
});

canvas.set_onpointerdown(Some(onpointerdown.as_ref().unchecked_ref()));
canvas.set_onpointermove(Some(onpointermove.as_ref().unchecked_ref()));

// Keep closures alive
onpointerdown.forget();
onpointermove.forget();
```

---

## Performance Optimization

### Batch WebGL State Changes

**Before (inefficient):**

```rust
for object in &objects {
    gl.use_program(Some(&object.program));
    gl.bind_vertex_array(Some(&object.vao));
    for texture in &object.textures {
        gl.active_texture(texture.unit);
        gl.bind_texture(TEXTURE_2D, Some(&texture.handle));
    }
    gl.draw_elements(...);
}
// Many redundant state changes
```

**After (optimized):**

```rust
struct RenderState {
    current_program: Option<WebGlProgram>,
    current_vao: Option<WebGlVertexArrayObject>,
    current_textures: [Option<WebGlTexture>; 16],
}

impl RenderState {
    fn use_program(&mut self, gl: &WebGl2RenderingContext, program: &WebGlProgram) {
        if self.current_program.as_ref() != Some(program) {
            gl.use_program(Some(program));
            self.current_program = Some(program.clone());
        }
    }
    
    // Similar for VAOs and textures...
}

// Usage
let mut state = RenderState::default();
for object in &objects {
    state.use_program(&gl, &object.program);
    state.bind_vao(&gl, &object.vao);
    // ...
}
```

### Object Pooling

**`src/pool.rs`:**

```rust
use std::collections::VecDeque;

pub struct ObjectPool<T> {
    available: VecDeque<T>,
    factory: Box<dyn Fn() -> T>,
}

impl<T> ObjectPool<T> {
    pub fn new<F>(factory: F, initial_size: usize) -> Self
    where
        F: Fn() -> T + 'static,
    {
        let mut available = VecDeque::with_capacity(initial_size);
        for _ in 0..initial_size {
            available.push_back(factory());
        }
        
        ObjectPool {
            available,
            factory: Box::new(factory),
        }
    }
    
    pub fn acquire(&mut self) -> T {
        self.available.pop_front()
            .unwrap_or_else(|| (self.factory)())
    }
    
    pub fn release(&mut self, obj: T) {
        self.available.push_back(obj);
    }
}
```

**Usage:**

```rust
// Pool of Vec<f32> buffers
let mut pool = ObjectPool::new(|| Vec::with_capacity(4096), 10);

fn process_data(pool: &mut ObjectPool<Vec<f32>>) {
    let mut buffer = pool.acquire();
    buffer.clear();
    
    // Use buffer...
    
    pool.release(buffer);  // Reuse instead of allocating
}
```

### SIMD-Friendly Algorithms

```rust
// Enable target features for SIMD
#[cfg(target_arch = "wasm32")]
use std::arch::wasm32::*;

pub fn sum_squares(data: &[f32]) -> f32 {
    // Rust will auto-vectorize this loop on WASM with SIMD enabled
    data.iter().map(|x| x * x).sum()
}

// For explicit SIMD (requires nightly + wasm-simd feature):
#[cfg(all(target_arch = "wasm32", target_feature = "simd128"))]
pub fn sum_squares_simd(data: &[f32]) -> f32 {
    let mut sum = f32x4_splat(0.0);
    
    for chunk in data.chunks_exact(4) {
        let v = f32x4(chunk[0], chunk[1], chunk[2], chunk[3]);
        sum = f32x4_add(sum, f32x4_mul(v, v));
    }
    
    // Horizontal sum
    f32x4_extract_lane::<0>(sum)
        + f32x4_extract_lane::<1>(sum)
        + f32x4_extract_lane::<2>(sum)
        + f32x4_extract_lane::<3>(sum)
}
```

### Minimize Allocations in Hot Paths

**Before:**

```rust
fn process_frame(&mut self) {
    let mut temp = Vec::new();  // ❌ Allocates every frame
    for sample in &self.samples {
        temp.push(sample * 2.0);
    }
}
```

**After:**

```rust
struct Processor {
    samples: Vec<f32>,
    temp_buffer: Vec<f32>,  // ✅ Pre-allocated
}

fn process_frame(&mut self) {
    self.temp_buffer.clear();
    for sample in &self.samples {
        self.temp_buffer.push(sample * 2.0);
    }
}
```

---

## Testing & Debugging

### Unit Testing with wasm-bindgen-test

**`Cargo.toml`:**

```toml
[dev-dependencies]
wasm-bindgen-test = "0.3"
```

**`tests/web.rs`:**

```rust
use wasm_bindgen_test::*;

wasm_bindgen_test_configure!(run_in_browser);

#[wasm_bindgen_test]
fn test_fft_size() {
    let fft = FFT::new(1024);
    assert_eq!(fft.size(), 1024);
}

#[wasm_bindgen_test]
async fn test_api_client() {
    let client = ApiClient::new("/api".to_string());
    let result = client.get::<Config>("/config").await;
    assert!(result.is_ok());
}
```

**Run tests:**

```bash
wasm-pack test --headless --firefox
wasm-pack test --headless --chrome
```

### Browser Console Logging

```rust
// Simple logging
web_sys::console::log_1(&"Hello from Rust!".into());

// Multiple arguments
web_sys::console::log_2(
    &"Value:".into(),
    &JsValue::from_f64(42.0),
);

// Error logging
web_sys::console::error_1(&"Something went wrong!".into());

// Timing
web_sys::console::time_with_label("render");
// ... code to time ...
web_sys::console::time_end_with_label("render");
```

### Debug Macros

**`src/debug.rs`:**

```rust
#[macro_export]
macro_rules! log {
    ($($arg:tt)*) => {
        web_sys::console::log_1(&format!($($arg)*).into());
    };
}

#[macro_export]
macro_rules! error {
    ($($arg:tt)*) => {
        web_sys::console::error_1(&format!($($arg)*).into());
    };
}
```

**Usage:**

```rust
log!("Processing {} samples", samples.len());
error!("Failed to compile shader: {}", err);
```

### Performance Profiling

**Chrome DevTools:**

1. Open DevTools → Performance tab
2. Record profile while using app
3. WASM functions show as `wasm-function[N]`
4. Use `console.time/timeEnd` to mark sections

**Rust profiling attributes:**

```rust
#[inline(never)]  // Prevent inlining for profiling
fn expensive_function() {
    // ...
}

#[inline(always)]  // Force inline for hot paths
fn cheap_function() {
    // ...
}
```

---

## Complete Example: Simple Visualizer

Putting it all together:

**`src/lib.rs`:**

```rust
use wasm_bindgen::prelude::*;
use web_sys::{HtmlCanvasElement, WebGl2RenderingContext};
use std::rc::Rc;
use std::cell::RefCell;

mod shader;
mod texture;
mod websocket;

use shader::Shader;
use texture::Texture;
use websocket::DataStream;

#[wasm_bindgen(start)]
pub fn init() {
    console_error_panic_hook::set_once();
}

#[wasm_bindgen]
pub fn start_visualizer() -> Result<(), JsValue> {
    let window = web_sys::window().unwrap();
    let document = window.document().unwrap();
    let canvas = document
        .get_element_by_id("canvas")
        .unwrap()
        .dyn_into::<HtmlCanvasElement>()?;
    
    let gl = canvas
        .get_context("webgl2")?
        .unwrap()
        .dyn_into::<WebGl2RenderingContext>()?;
    
    // Set up rendering
    let shader = Shader::new(&gl, VERTEX_SHADER, FRAGMENT_SHADER)?;
    let texture = Rc::new(RefCell::new(
        Texture::from_float_array(&gl, &vec![0.0; 4096 * 512], 4096, 512)?
    ));
    
    // Connect to data stream
    let texture_clone = texture.clone();
    let _stream = DataStream::connect("ws://localhost:8080/data", move |samples| {
        // Update texture with new data
        texture_clone
            .borrow()
            .update_subimage(&gl, samples, 0, 0, 4096, 1)
            .unwrap();
    })?;
    
    // Start render loop
    setup_render_loop(gl, shader, texture);
    
    Ok(())
}

const VERTEX_SHADER: &str = r#"#version 300 es
in vec2 aPosition;
out vec2 vTexCoord;
void main() {
    gl_Position = vec4(aPosition, 0.0, 1.0);
    vTexCoord = aPosition * 0.5 + 0.5;
}
"#;

const FRAGMENT_SHADER: &str = r#"#version 300 es
precision highp float;
in vec2 vTexCoord;
out vec4 color;
uniform sampler2D uTexture;
void main() {
    float value = texture(uTexture, vTexCoord).r;
    color = vec4(value, value, value, 1.0);
}
"#;

// Render loop implementation...
```

---

## Deployment

### Production Build

```bash
#!/bin/bash
# build-prod.sh

# Clean previous build
rm -rf pkg/

# Build with optimizations
wasm-pack build --target web --release

# Further optimize with wasm-opt (from binaryen)
if command -v wasm-opt &> /dev/null; then
    wasm-opt -Oz \
        --enable-simd \
        --enable-bulk-memory \
        -o pkg/optimized.wasm \
        pkg/my_wasm_app_bg.wasm
    mv pkg/optimized.wasm pkg/my_wasm_app_bg.wasm
fi

# Gzip for serving
gzip -k pkg/*.wasm
gzip -k pkg/*.js

echo "Build complete! Files in pkg/"
```

### Server Configuration (Nginx)

```nginx
server {
    listen 80;
    server_name myapp.example.com;
    
    root /var/www/myapp;
    
    # Enable gzip
    gzip on;
    gzip_types application/wasm application/javascript;
    
    # WASM MIME type
    types {
        application/wasm wasm;
    }
    
    # Cache static assets
    location /pkg/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }
    
    # CORS for SharedArrayBuffer (if using threads)
    add_header Cross-Origin-Opener-Policy "same-origin";
    add_header Cross-Origin-Embedder-Policy "require-corp";
}
```

---

## Resources

### Documentation
- [wasm-bindgen Guide](https://rustwasm.github.io/wasm-bindgen/)
- [web-sys API Docs](https://rustwasm.github.io/wasm-bindgen/api/web_sys/)
- [Rust WASM Book](https://rustwasm.github.io/docs/book/)

### Tools
- [wasm-pack](https://rustwasm.github.io/wasm-pack/) - Build tool
- [twiggy](https://github.com/rustwasm/twiggy) - Binary size profiler
- [wasm-opt](https://github.com/WebAssembly/binaryen) - Optimizer

### Examples
- [Maia SDR](https://github.com/maia-sdr/maia-sdr) - Real-world production app
- [Rust WASM Examples](https://github.com/rustwasm/wasm-bindgen/tree/main/examples)

---

**Happy WASM hacking!** 🦀🚀
