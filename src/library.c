// Calls, variables, constants and members, as a library and as a program.
// `//?` lines are answers the compiler doesn't give: see README.md.
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define N __attribute__((noinline))

struct cell {
  u16 a;
  u32 b[4];
  u8 c;
};
struct dev {
  u32 id;
  struct cell in[3];
  struct dev *next;
};

u32 table[4] = {0xCAFEBABE, 3, 5, 7};
struct dev *current;
u32 count;

//? const 0x12345: far
N u32 far(u32 x) { return x + 0x12345; }

//? const 0x54321: near
N u32 near(int x) { return x == 0x54321 ? 2 : x; }

//? mem pick: read dev.in[2].b[1], read dev.in[*].c
N u32 pick(struct dev *d, int i) { return d->in[2].b[1] + d->in[i].c; }

//? mem mark: write dev.in[*].a
N void mark(struct dev *d, int i) { d->in[i].a = 0x88; }

//? mem follow: read dev.next, read dev.id
N u32 follow(struct dev *d) { return d->next->id; }

N u32 entry_of(u32 i) { return table[i & 3]; }
N void select(struct dev *d) { current = d; }
N struct dev *selected(void) { return current; }
N void tally(u32 n) { count += n; }

// calls itself
N u32 walk(struct dev *d) { return d ? walk(d->next) * 3 + walk(d + 1) + d->id : 0; }

// five arguments and more: on the stack where the registers run out
N u32 many(u32 a, u32 b, u32 c, u32 d, u32 e, u32 f, u32 g, u32 h, u32 i, u32 j) {
  tally(a ^ j);
  return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h + 9 * i + 10 * j;
}

//? args many: 0x11 0x22 0x33 0x44 0x55 0x66 0x77 0x88 0x99 0xaa
N u32 call_many(void) {
  return many(0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xaa) + 1;
}

// only a pointer refers to it
N u32 pointed(u32 x) { return x ^ 0x5a5a; }
u32 (*hook)(u32) = pointed;

// nothing refers to it
N u32 forgotten(u32 x) { return x * 0x1f + 0x77; }

// a jump table where the compiler makes one
//? switch kind: 0 1 2 3 4 5 6 7 8 9
N u32 kind(struct dev *d, int c) {
  switch (c) {
  case 0: return near(d->id);
  case 1: return entry_of(d->id);
  case 2: select(d); return 2;
  case 3: return pick(d, 2);
  case 4:
  case 5: mark(d, 1); return 1;
  case 6: return far(d->id);
  case 7: mark(d, 2); return 7;
  case 8: select(d->next); return 8;
  case 9: tally(9); return 9;
  default: return 0;
  }
}

u32 start(struct dev *d, int i) {
  select(d);
  mark(d, i);
  return pick(d, i) + entry_of(i) + far(i) + near(i) + kind(d, i) + walk(d) + call_many() + follow(selected()) +
         hook(i);
}
