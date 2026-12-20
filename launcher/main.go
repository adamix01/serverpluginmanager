// Windows x64 bootstrap. No system Python, network access or administrator rights required.
package main

import (
	"archive/zip"
	"bytes"
	_ "embed"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unsafe"
)

//go:embed runtime.zip
var runtimeZip []byte

func unpack(root string) error {
	zr, err := zip.NewReader(bytes.NewReader(runtimeZip), int64(len(runtimeZip)))
	if err != nil {
		return err
	}
	for _, f := range zr.File {
		name := filepath.FromSlash(f.Name)
		if !filepath.IsLocal(name) || !f.Mode().IsRegular() {
			return fmt.Errorf("invalid entry")
		}
		dest := filepath.Join(root, name)
		if err := os.MkdirAll(filepath.Dir(dest), 0700); err != nil {
			return err
		}
		src, err := f.Open()
		if err != nil {
			return err
		}
		out, err := os.OpenFile(dest, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600)
		if err != nil {
			src.Close()
			return err
		}
		_, e := io.Copy(out, src)
		src.Close()
		e2 := out.Close()
		if e != nil {
			return e
		}
		if e2 != nil {
			return e2
		}
	}
	return nil
}
func run() error {
	me, err := os.Executable()
	if err != nil {
		return err
	}
	root, err := os.MkdirTemp("", "SPM-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(root)
	if err = unpack(root); err != nil {
		return err
	}
	args := []string{"-I", "-B", filepath.Join(root, "app", "start.py"), me}
	// Only allow the internal launch modes. The application never interprets a file path supplied via argv as code.
	if len(os.Args) == 3 && (os.Args[1] == "--trial" || os.Args[1] == "--redirect") {
		args = append(args, os.Args[1], os.Args[2])
	}
	if len(os.Args) == 2 && os.Args[1] == "--recovery" {
		args = append(args, "--recovery")
	}
	cmd := exec.Command(filepath.Join(root, "pythonw.exe"), args...)
	cmd.Dir = root
	env := []string{}
	for _, v := range os.Environ() {
		k := strings.ToUpper(strings.SplitN(v, "=", 2)[0])
		switch k {
		case "TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH", "PYTHONPATH", "PYTHONHOME", "PYTHON_KEYRING_BACKEND":
			continue
		}
		env = append(env, v)
	}
	cmd.Env = append(env, "TCL_LIBRARY="+filepath.Join(root, "tcl", "tcl8.6"), "TK_LIBRARY="+filepath.Join(root, "tcl", "tk8.6"))
	return cmd.Run()
}
func main() {
	if err := run(); err != nil {
		title, _ := syscall.UTF16PtrFromString("ServerPlugin Manager")
		msg, _ := syscall.UTF16PtrFromString("Nie udało się uruchomić programu. Sprawdź wolne miejsce i dostęp do katalogu tymczasowego.\n" + err.Error())
		syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(msg)), uintptr(unsafe.Pointer(title)), 16)
	}
}
