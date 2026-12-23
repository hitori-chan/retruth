//! A Rust program's literals. They lie one after another with no NUL between
//! them; what uses one has its length beside its address.
#![no_std]

use core::ptr::{read_volatile, write_volatile};

#[unsafe(no_mangle)]
pub static mut SINK: usize = 0;

/// Takes a literal as code does: where it is, and how long.
#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn emit(text: *const u8, len: usize) -> u32 {
    unsafe {
        write_volatile(&raw mut SINK, text as usize ^ len);
        read_volatile(&raw const SINK) as u32
    }
}

fn say(text: &str) -> u32 {
    emit(text.as_ptr(), text.len())
}

/// The length is a number in the code.
#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn fails(why: u32, x: u32) -> u32 {
    match why {
        0 => say("connection refused") + x,
        1 => say("broken pipe") * (x | 1),
        2 => say("already exists") ^ x,
        _ => say("other error"),
    }
}

/// More than one byte to a character, a line's end, and a single one.
#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn odd(x: u32) -> u32 {
    let n = say("na\u{ef}ve caf\u{e9}, \u{6771}\u{4eac}") * (x | 1);
    n ^ say("two\nlines\tand a tab\n") + say("?")
}

/// Addresses and lengths in a table.
#[unsafe(no_mangle)]
pub static PLACES: [&str; 4] = [
    "north by northwest",
    "south of the border",
    "east of eden",
    "west side story",
];

#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn place(i: usize) -> u32 {
    say(PLACES[i & 3])
}

pub struct Command {
    pub name: &'static str,
    pub code: u32,
    pub help: &'static str,
}
#[unsafe(no_mangle)]
pub static COMMANDS: [Command; 3] = [
    Command {
        name: "open",
        code: 17,
        help: "starts a session with the named host",
    },
    Command {
        name: "upload",
        code: 34,
        help: "sends a file to it",
    },
    Command {
        name: "remove",
        code: 51,
        help: "takes one away again",
    },
];

#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn command(code: u32) -> u32 {
    let mut n = 0;
    for c in &COMMANDS {
        if c.code == code {
            n ^= say(c.name) + say(c.help);
        }
    }
    n
}

/// LLVM makes two tables of this, of offsets and of lengths.
#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn color(n: u32) -> u32 {
    say(match n {
        0 => "crimson",
        1 => "ultramarine",
        2 => "chartreuse",
        3 => "vermilion",
        4 => "aquamarine",
        5 => "burnt sienna",
        _ => "transparent",
    })
}

/// Copied, not pointed to.
#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn copied(to: &mut [u8; 23]) {
    *to = *b"nothing more to be sent";
}

#[unsafe(no_mangle)]
#[inline(never)]
pub extern "C" fn start(i: u32, to: &mut [u8; 23]) -> u32 {
    copied(to);
    fails(i, i) ^ odd(i) ^ place(i as usize) ^ command(i) ^ color(i)
}
