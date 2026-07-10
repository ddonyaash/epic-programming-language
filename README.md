# EPIC++ Programming Language

EPIC++ is a statically typed, low-level programming language that compiles to LLVM IR. It combines familiar high-level syntax with manual memory management, pointers, and structs.

This repository contains a reference compiler for EPIC++ written in Python using `llvmlite` and ANTLR4.

## Features

- Static typing with support for integers, floats, booleans, characters, pointers, arrays, and structs
- Manual memory management (`new` / `delete`)
- Pointer arithmetic and dereferencing
- First-class functions
- Control flow (`if`, `while`, `for`, `break`, `continue`)
- LLVM-based compilation with optimizations
- Simple foreign function interface via system calls

## Requirements

- Python 3.10+
- [ANTLR4](https://www.antlr.org/) with Python runtime
- `llvmlite`

Install dependencies:

```bash
pip install antlr4-python3-runtime antlr4-tools llvmlite
```

## Building the Grammar

Before using the compiler, generate the parser:

```bash
antlr4 EpicPP.g4 -Dlanguage=Python3 -visitor
```

## Usage

Compile and run an EPIC++ program:

```bash
python runner.py path/to/program.epp
```

This will:
- Generate LLVM IR (`.ll`)
- Compile it to bitcode (`.bc`)
- Apply optimizations (`.opt.bc`)
- Execute the program

You can inspect the generated LLVM IR using `llvm-dis`:

```bash
llvm-dis program.bc -o -
```

## Language Overview

### Types

EPIC++ supports the following built-in types:

| Type     | Description              |
|----------|--------------------------|
| `i32`    | 32-bit signed integer    |
| `i64`    | 64-bit signed integer    |
| `f32`    | 32-bit floating point    |
| `f64`    | 64-bit floating point    |
| `char`   | 8-bit character          |
| `bool`   | Boolean (`true` / `false`) |
| `*T`     | Pointer to type `T`      |
| `T[]`    | Array of type `T`        |

User-defined `struct` types are also supported.

### Memory Management

Memory is managed manually:

```epic
var p: *i64 = new i64;
*p = 42;
delete p;
```

Arrays can be allocated with a size:

```epic
var arr: *i64 = new[10] i64;
```

### Structs

```epic
struct Point {
    x: i64,
    y: i64,
}

var p: Point = Point { x: 10, y: 20 };
var pp: *Point = new Point;
pp->x = 5;
```

### Functions

Functions support parameters, return values, and recursion:

```epic
fn add(a: i64, b: i64): i64 {
    return a + b;
}

fn main(): i64 {
    write(add(2, 3), '\n');
    return 0;
}
```

## Project Structure

```
.
├── EpicPP.g4           # ANTLR grammar
├── runner.py           # Main entry point
├── codegen.py          # LLVM code generation
├── runtime.py          # System functions injection
├── parseutil.py        # Helper utilities
├── test.py             # Test runner
└── tests/              # Test cases
```

## Development

The compiler is implemented in a single pass using ANTLR visitors. The core logic lives in `codegen.py`.

To run all tests:

```bash
python test.py
```

To run tests for a specific group:

```bash
python test.py 5
```

