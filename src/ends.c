// Where functions end: at a call that never returns, at a trap, at a jump to
// another function.
typedef unsigned int u32;
#define N __attribute__((noinline))
#define HIDDEN __attribute__((visibility("hidden")))

#ifdef _WIN32
#define IMPORT extern __declspec(dllimport)
#else
#define IMPORT extern
#endif

#if defined __PIC__ || defined IMPORTS // nothing in the file says which returns
IMPORT __attribute__((noreturn)) void stop(const char *why, u32 at);
IMPORT void note(u32 x);
IMPORT void complain(u32 fatal);
IMPORT void report(u32 level);
IMPORT u32 use(u32 x);
#else
u32 noted;
N __attribute__((noreturn)) void stop(const char *why, u32 at) {
  for (;;) noted = at + why[0];
}
N void note(u32 x) { noted += x; }
N void complain(u32 fatal) {
  while (fatal) noted = fatal;
  noted = 1;
}
N void report(u32 level) {
  while (level > 20) noted = level;
  noted = level;
}
N u32 use(u32 x) { return noted ^ x; }
#endif

N u32 checked(u32 *p, u32 i) {
  if (!p) stop("no pointer", i);
  if (i > 9) stop("too far", i);
  return p[i] + use(i);
}

// only a pointer refers to it, and it follows a call that never returns
HIDDEN N u32 pointed(u32 x) { return use(x) * 3 + 1; }
u32 (*hook[1])(u32) = {pointed};

// it always stops, so whoever calls it goes no further either
N void refuse(u32 x) { stop("refused", x); }
N u32 after_refuse(u32 x) { return use(x + 4) - 1; }

// `note` returns, though a function ends after a call of it
N u32 traps(u32 x) {
  if (x & 1) return use(x);
  note(x);
  __builtin_trap();
}
N u32 notes(u32 x) {
  note(x);
  return use(x) + 1;
}

// `complain` returns unless told not to, as glibc's `error` does
N void quits(u32 x) {
  complain(x | 1);
  __builtin_unreachable();
}
N u32 warns(u32 x) {
  complain(0);
  return use(x) - 5;
}

// so does `report`, and what follows is where the `if` joins, as with
// PostgreSQL's `ereport`
N void raises(u32 x) {
  report(x | 21);
  __builtin_unreachable();
}
N u32 mentions(u32 *p, u32 x) {
  if (__builtin_expect(x & 4, 4)) report(19);
  return p[2] + 1;
}

// functions end with a jump to it, and nothing calls it
HIDDEN u32 finish(u32 *p, u32 x);
N u32 one(u32 *p, u32 x) { return finish(p, use(x) + 1); }
N u32 two(u32 *p, u32 x) { return finish(p + 4, use(x + 2) - 1); }
HIDDEN N u32 finish(u32 *p, u32 x) { return p[0] > x ? p[1] * x + 3 : p[2] ^ x; }

u32 start(u32 *p, u32 i) {
  if (i == 77) refuse(i);
  if (i == 78) quits(i);
  if (i == 79) raises(i);
  return checked(p, i) + hook[0](i) + after_refuse(i) + traps(i | 1) + notes(i) + warns(i) + mentions(p, i) + one(p, i) + two(p, i);
}
