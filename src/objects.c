// What an object file has and a linked one doesn't: variables of other files,
// side by side and of no size it knows, each used past its first bytes or by
// an index. And its own next to one another. None is static: a relocation
// names the section of such a one, and not the variable.
#define N __attribute__((noinline))

struct box {
  long a, b, c[6];
  int d;
};
extern struct box first, second, third;
extern int list[], bounded[], words[], after;
struct box mine, yours = {1, 2};
int row[64], last;
int lend(struct box *b);

//? uses first+0x40: first_d
N int first_d(void) { return first.d; }

//? uses second: second_a
N long second_a(void) { return second.a; }

//? uses third+0x18: third_c
N void third_c(long v) { third.c[1] = v; }

//? uses list+0x30: from_twelve
N int from_twelve(long i) { return list[i + 12]; }

// eight of them, from 0x40 to 0x5c
//? uses bounded+0x40: one_of_eight
//? uses bounded+0x54: one_of_eight
//? uses bounded+0x60:
//? uses bounded+0x3c:
N int one_of_eight(int i) { return bounded[(i & 7) + 16]; }

//? uses words+0x8: every_fourth
N int every_fourth(int n) {
  int s = 0;
  for (int i = 0; i < n; i++) s = s * 3 + words[i * 4 + 2];
  return s;
}

//? uses after: set_after
N void set_after(int v) { after = v; }

//? uses mine+0x40: mine_d
N int mine_d(void) { return mine.d; }

//? uses yours+0x8: yours_b
//? uses yours+0x40:
N long yours_b(void) { return yours.b; }

//? uses row+0xfc: end_of_row
N int end_of_row(void) { return row[63]; }

//? uses last: set_last
N void set_last(int v) { last = v; }

// two calls of what another file has
N int lent(struct box *b) { return lend(b) + 1; }
N int lent_twice(struct box *b) { return lend(b + 1) * lend(b + 2); }
