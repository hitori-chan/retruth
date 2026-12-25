// Classes without a runtime library: with one base, with two, with a base that
// has two, a template's, an abstract one, and calls of their methods through a
// pointer. A `class` line has each one's direct bases in order, as its type
// information does.
//? class Reader:
//? class Writer:
//? class io::File: Reader Writer
//? class io::Log<int>: io::File
//? class Shape:
//? class Square: Shape
//? class Deep: Square
typedef unsigned int u32;
#define N __attribute__((noinline))

// what a typeinfo's own vtable pointer points to, from the C++ runtime
#ifdef _MSC_VER
extern "C" N int _purecall() { for (;;) __asm__ volatile(""); }
extern "C" extern int (*const type_info_vftable)() __asm__("??_7type_info@@6B@");
int (*const type_info_vftable)() = _purecall;
#else
extern "C" N void __cxa_pure_virtual() { for (;;) __asm__ volatile(""); }
namespace __cxxabiv1 {
struct __class_type_info { virtual void a(); };
struct __si_class_type_info { virtual void a(); };
struct __vmi_class_type_info { virtual void a(); };
void __class_type_info::a() {}
void __si_class_type_info::a() {}
void __vmi_class_type_info::a() {}
} // namespace __cxxabiv1
#endif

volatile u32 sink;
extern "C" N u32 note(u32 what) { sink = what; return what; }

struct Reader {
  virtual u32 read(u32 n);
  virtual u32 peek();
  u32 at = 1;
};
struct Writer {
  virtual u32 write(u32 n);
  virtual u32 flush();
  u32 to = 2;
};
u32 Reader::read(u32 n) { return note(n + 0x101); }
u32 Reader::peek() { return note(0x102); }
u32 Writer::write(u32 n) { return note(n + 0x103); }
u32 Writer::flush() { return note(0x104); }

namespace io {
struct File : Reader, Writer {
  u32 read(u32 n) override;
  u32 write(u32 n) override;
  virtual u32 close();
};
u32 File::read(u32 n) { return note(n + 0x201); }
u32 File::write(u32 n) { return note(n + to); }
u32 File::close() { return note(0x203); }
template <class T> struct Log : File {
  T lines[4];
  u32 write(u32 n) override { return note(n + 0x301 + sizeof(T)); }
};
} // namespace io

struct Shape {
  virtual u32 area() = 0;
  virtual u32 name() { return note(0x401); }
};
struct Square : Shape {
  u32 side = 3;
  u32 area() override { return note(side * side); }
};
struct Deep : Square {
  u32 name() override { return note(0x601); }
  virtual u32 depth() { return note(0x602); }
};

extern "C" {
N u32 use_reader(Reader *r) { return r->peek() + 1; }
N u32 use_writer(Writer *w, u32 n) { return w->write(n) + 1; }
N u32 use_shape(Shape *s) { return s->area() + 1; }
N u32 make(u32 n) {
  io::Log<int> log;
  io::File file;
  Deep deep;
  Square square;
  return use_reader(&log) + use_writer(&log, n) + use_reader(&file) + use_writer(&file, n) + use_shape(&deep) + use_shape(&square);
}
u32 start(u32 n) { return make(n); }
}
