import os, shutil, subprocess, tempfile, unittest
from qnxifslint import lint_text, parse
from qnxifslint.elf import read_elf

HERE = os.path.dirname(__file__)
EX = os.path.join(HERE, "..", "examples")

def rules(text, **kw):
    return {d.rule for d in lint_text(text, **kw)}

GOOD_BOOT = """[virtual=x86_64,elf] .bootstrap = {
    startup-x86 -v
    PATH=/proc/boot LD_LIBRARY_PATH=/proc/boot procnto-smp-instr
}
"""

class Examples(unittest.TestCase):
    def test_good_is_clean(self):
        with open(os.path.join(EX, "good.build")) as f:
            self.assertEqual(lint_text(f.read()), [])

    def test_broken_finds_everything(self):
        with open(os.path.join(EX, "broken.build")) as f:
            r = {d.rule for d in lint_text(f.read())}
        for want in ["attr-comma-space", "bad-cpu", "procnto-variant", "libpath-procboot",
                     "wait-before-start", "missing-binary", "bad-cpu-modifier",
                     "blocking-foreground", "bad-perms", "duplicate-target", "unclosed-inline"]:
            self.assertIn(want, r)

class Syntax(unittest.TestCase):
    def test_space_around_equals(self):
        self.assertIn("attr-space", rules("[perms = 0755] ls\n"))
    def test_multi_block(self):
        self.assertIn("attr-multi-block", rules("[uid=0] [gid=0] ls\n"))
    def test_sticky_attrs(self):
        bf = parse("[uid=0]\nls\ncat\n")
        self.assertTrue(all(e.attrs.get("uid") == "0" for e in bf.entries))
    def test_brace_on_same_line(self):
        self.assertIn("brace-position", rules("hello = { echo hi }\n"))
    def test_physical_rejected(self):
        self.assertIn("physical-model", rules("[physical=aarch64le,raw] .b = {\nstartup-x\nprocnto-smp-instr\n}\n"))

class Script(unittest.TestCase):
    def script(self, body, files="ksh\n"):
        return rules(GOOD_BOOT + "[+script] .s = {\n" + body + "\n}\n" + files)
    def test_wait_after_driver_ok(self):
        r = self.script("devc-ser8250 &\nwaitfor /dev/ser1\nreopen /dev/ser1\nksh",
                        "ksh\ndevc-ser8250\n")
        self.assertNotIn("wait-before-start", r)
    def test_wait_bad_time(self):
        self.assertIn("bad-wait-time", self.script("slogger2 &\nwaitfor /dev/slog 2.55\nksh",
                                                    "ksh\nslogger2\n"))
    def test_full_path_outside_image_ok(self):
        self.assertNotIn("missing-binary", self.script("/usr/bin/app &\nksh"))
    def test_ksh_last_is_fine(self):
        self.assertNotIn("blocking-foreground", self.script("ksh"))

@unittest.skipUnless(shutil.which("gcc"), "needs gcc to make a test ELF")
class Elf(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        lib = os.path.join(self.d, "libfoo.so")
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", lib, "-Wl,-soname,libfoo.so",
                               "-x", "c", "-"], input=b"int foo(void){return 1;}", check=True)
        subprocess.run(["gcc", "-o", os.path.join(self.d, "app"), "-x", "c", "-", "-L", self.d,
                               "-lfoo"], input=b"int foo(void); int main(void){return foo();}", check=True)
    def tearDown(self):
        shutil.rmtree(self.d)
    def test_reader(self):
        info = read_elf(os.path.join(self.d, "app"))
        self.assertIn("libfoo.so", info["needed"])
    def test_missing_library_and_linker(self):
        r = rules(GOOD_BOOT + "app\n", staging=[self.d])
        self.assertIn("missing-library", r)
        self.assertIn("no-runtime-linker", r)
    def test_arch_mismatch(self):
        text = GOOD_BOOT.replace("x86_64,elf", "aarch64le,raw") + "app\nlibfoo.so\n"
        self.assertIn("arch-mismatch", rules(text, staging=[self.d]))

if __name__ == "__main__":
    unittest.main()
