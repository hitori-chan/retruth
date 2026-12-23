/* Accesses at an offset from a pointer, in every way a compiler makes one:
 * far ones, loops that step the pointer, one of two pointers, copies, an
 * array's first element, reads nothing uses. No two functions have an offset
 * in common; those with no line touch their own frame alone. */
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long long u64;
#define AT(p, n, T) (*(T volatile *)((char *)(p) + (n)))
void *g_root; void *g_tab[8];
#ifdef _WIN32
int _fltused; // what Microsoft's linker wants of a program with floating point
#endif
#ifdef __PIC__
extern void *get(int); extern void put(void *);
#else
__attribute__((noinline)) void *get(int n) { return g_tab[n & 7]; }
__attribute__((noinline)) void put(void *p) { g_root = p; }
#endif
/* plain */
//? at 0x28c: read r_small
u32 r_small(void *p) { return AT(p, 0x28c, u32); }
//? at 0x29c: write w_small
void w_small(void *p, u32 v) { AT(p, 0x29c, u32) = v; }
//? at 0x2ab: read r_byte
u8 r_byte(void *p) { return AT(p, 0x2ab, u8); }
//? at 0x1334: read r_past4k
u32 r_past4k(void *p) { return AT(p, 0x1334, u32); }
//? at 0x2358: write w_past4k
void w_past4k(void *p, u32 v) { AT(p, 0x2358, u32) = v; }
//? at 0x12345: read r_far
u8 r_far(void *p) { return AT(p, 0x12345, u8); }
//? at 0x23456c: write w_far
void w_far(void *p, u32 v) { AT(p, 0x23456c, u32) = v; }
//? at 0x45678: write w_twofar
//? at 0x4567c: write w_twofar
void w_twofar(void *p, u32 v) { AT(p, 0x45678, u32) = v; AT(p, 0x4567c, u32) = v; }
//? at -0x1d8: read r_neg
u32 r_neg(void *p) { return AT(p, -0x1d8, u32); }
/* where the pointer comes from */
//? at 0x3a4: read r_global
u32 r_global(void) { return AT(g_root, 0x3a4, u32); }
//? at 0x3b4: read r_loaded
u32 r_loaded(void **pp) { return AT(pp[3], 0x3b4, u32); }
//? at 0x3c4: read r_returned
u32 r_returned(int n) { return AT(get(n), 0x3c4, u32); }
//? at 0x3d4: read r_kept
u32 r_kept(void *p) { put(p); return AT(p, 0x3d4, u32); }
//? at 0x3e4: read r_either
u32 r_either(void *p, void *q, int c) { return AT(c ? p : q, 0x3e4, u32); }
//? at 0x3f4: read r_table
u32 r_table(int i) { return AT(g_tab[i], 0x3f4, u32); }
/* loops */
//? at 0x404: read loop_same
u32 loop_same(void *p, int n) { u32 s = 0; for (int i = 0; i < n; i++) s += AT(p, 0x404, u32); return s; }
struct rec { u32 a, b, c; u32 d; u8 e[32]; };
struct many { u8 pad[0x510]; struct rec r[16]; };
//? at 0x51c: read loop_field
u32 loop_field(struct many *m, int n) { u32 s = 0; for (int i = 0; i < n; i++) s += AT(&m->r[i], 0xc, u32); return s; }
//? at 0x614: read loop_wait
void loop_wait(void *p) { while (!(AT(p, 0x614, u32) & 1)) ; }
//? at 0x624: write loop_list
void loop_list(void *p) { while (p) { AT(p, 0x624, u32) = 0; p = AT(p, 8, void *); } }
//? at 0x5634: read loop_far, write loop_far
void loop_far(void *p, int n) { for (int i = 0; i < n; i++) AT(p, 0x5634, u32) += i; }
//? at 0x634: write loop_call
void loop_call(void *p, int n) { for (int i = 0; i < n; i++) { put(p); AT(p, 0x634, u32) = i; } }
/* wide accesses that cover it */
struct pr { u8 pad[0x700]; u64 x, y; };
//? at 0x708: read pair_second
u64 pair_second(struct pr *p) { return p->x + p->y; }
struct blk { u8 pad[0x780]; u64 v[4]; };
//? at 0x790: write copy_in
void copy_in(struct blk *p, u64 *q) { __builtin_memcpy(p->v, q, 32); }
struct zed { u8 pad[0x80]; u64 v[4]; };
//? at 0x90: write zero_in
void zero_in(struct zed *p) { __builtin_memset(p->v, 0, 32); }
/* read-modify-write, atomics, floats */
//? at 0x804: read rmw, write rmw
void rmw(void *p) { AT(p, 0x804, u32) |= 4; }
//? at 0x814: read atom_add, write atom_add
u32 atom_add(u8 *p) { return __atomic_fetch_add((u32 *)(p + 0x814), 1, __ATOMIC_SEQ_CST); }
//? at 0x824: read atom_load
u32 atom_load(u8 *p) { return __atomic_load_n((u32 *)(p + 0x824), __ATOMIC_ACQUIRE); }
//? at 0x834: write atom_store
void atom_store(u8 *p) { __atomic_store_n((u32 *)(p + 0x834), 7, __ATOMIC_RELEASE); }
//? at 0x844: read atom_cas, write atom_cas
int atom_cas(u8 *p, u32 e) { return __atomic_compare_exchange_n((u32 *)(p + 0x844), &e, 9, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE); }
//? at 0x858: read r_double
double r_double(void *p) { return AT(p, 0x858, double); }
//? at 0x864: write w_float
void w_float(void *p, float v) { AT(p, 0x864, float) = v; }
/* its own frame, plain and realigned */
u32 stack_obj(void) { u8 s[0xa00]; put(s); return AT(s, 0x8c4, u32); }
u32 stack_aligned(void) { _Alignas(64) u8 s[0xa00]; put(s); return AT(s, 0x8d4, u32); }
void stack_aligned_w(int n) { _Alignas(128) u8 s[0xa00]; AT(s, 0x8e4, u32) = n; put(s); }
/* an index beside the offset */
//? at 0xa14: read indexed
u8 indexed(u8 *p, u64 i) { return AT(p + i, 0xa14, u8); }
//? at 0xa24: read indexed4
u32 indexed4(u8 *p, u64 i) { return AT(p + 4 * i, 0xa24, u32); }
/* a parameter changed on the way */
//? at 0xb34: read stepped
u32 stepped(u8 *p, int c) { if (c) p += 0x1000; return AT(p, 0xb34, u32); }
//? at 0xc04: read in_switch
//? at 0xc14: read in_switch
//? at 0xc24: write in_switch
//? at 0xc34: read in_switch
//? at 0xc54: read in_switch
u32 in_switch(void *p, int c) { switch (c) { case 1: return AT(p, 0xc04, u32); case 2: put(p); return AT(p, 0xc14, u32) + 1; case 3: AT(p, 0xc24, u32) = 3; return 7; case 4: return AT(p, 0xc34, u32) * 5; case 9: get(9); return AT(p, 0xc54, u32) ^ 9;} return 0; }
//? at 0xc64: read merged
//? at 0xc74: read merged
//? at 0xc88: read merged
u32 merged(void *p, int c) { switch (c) { case 1: return AT(p, 0xc64, u32); case 2: return AT(p, 0xc74, u32); case 7: return AT(p, 0xc88, u32); } return 0; }
/* many fields of one object, far: a base is shared */
//? at 0x9104: write far_many
//? at 0x9114: write far_many
//? at 0x9124: write far_many
//? at 0x9134: write far_many
void far_many(void *p) { AT(p, 0x9104, u32) = 1; AT(p, 0x9114, u32) = 2; AT(p, 0x9124, u32) = 3; AT(p, 0x9134, u32) = 4; }
//? at 0xd04: write tail
void tail(void *p) { AT(p, 0xd04, u32) = 1; put(p); }
/* one of two pointers, each with an offset of its own */
//? at 0xe24: read choice
//? at 0xf34: read choice
u32 choice(u8 *p, u8 *q, int c) { u8 *x; if (c) { put(p); x = p + 0xe00; } else { put(q); x = q + 0xf10; } put(0); return AT(x, 0x24, u32); }
/* a loop that steps from the end, one with two steps, one over a pointer's own array */
//? at 0x1048: write loop_down
void loop_down(u8 *p, int n) { for (u8 *x = p + 0x1048 + 16 * 8; x >= p + 0x1048; x -= 16) { put(0); AT(x, 0, u32) = n; } }
//? at 0x1118: read loop_uneven
u32 loop_uneven(u8 *p, int n) { u32 s = 0; u8 *x = p + 0x1108; while (n--) { s += AT(x, 0x10, u32); if (s & 1) x += 8; x += 24; put(0); } return s; }
//? at 0x1204: write loop_nested
void loop_nested(u8 *p, int n) { for (int i = 0; i < n; i++) for (int j = 0; j < n; j++) AT(p + i * 0x60 + j * 8, 0x1204, u32) = i ^ j; }
/* a read for its effect alone */
//? at 0x1304: read unused
void unused(void *p) { (void)AT(p, 0x1304, u32); }
//? at 0x1314: read unused_loop
void unused_loop(void *p, int n) { while (n--) (void)AT(p, 0x1314, u32); }
/* text and blocks copied */
#ifdef __PIC__ // by functions a file without symbols has no name for
extern void *memcpy(void *, const void *, unsigned long); extern void *memset(void *, int, unsigned long);
//? at 0x1408: write text_in
void text_in(u8 *p) { __builtin_memcpy(p + 0x1404, "hello, world of text", 21); }
//? at 0x1604: write copy_call
void copy_call(u8 *p) { u8 s[0x400]; put(s); memcpy(p + 0x1504, s, 0x400); }
//? at 0x1b04: read copy_from
void copy_from(u8 *p) { u8 s[0x200]; memcpy(s, p + 0x1a04, 0x200); put(s); }
//? at 0x1e04: write set_call
void set_call(u8 *p) { memset(p + 0x1d04, 0, 0x300); }
#endif
/* inside an inner object got from another */
//? at 0x2154: read inner
u32 inner(u8 *p) { u8 *q = p + 0x2100; put(q); return AT(q, 0x54, u32); }
#ifndef __PIC__ // no symbol says where these start: a table has them
void *const all[] = {
    r_small, w_small, r_byte, r_past4k, w_past4k, r_far, w_far, w_twofar,
    r_neg, r_global, r_loaded, r_returned, r_kept, r_either, r_table, loop_same,
    loop_field, loop_wait, loop_list, loop_far, loop_call, pair_second, copy_in, zero_in,
    rmw, atom_add, atom_load, atom_store, atom_cas, r_double, w_float, stack_obj,
    stack_aligned, stack_aligned_w, indexed, indexed4, stepped, in_switch, merged, far_many,
    tail, choice, loop_down, loop_uneven, loop_nested, unused, unused_loop, inner,
};
u32 start(int i, void *p) { return ((u32 (*)(void *))all[i])(p) + 1; }
#endif
