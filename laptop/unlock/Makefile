# Builds the DLL on Linux with mingw-w64.
CROSS ?= x86_64-w64-mingw32-
OUT   ?= ../dist

CXXFLAGS = -std=c++17 -Os -DUNICODE -D_UNICODE -DWINVER=0x0A00 -D_WIN32_WINNT=0x0A00 -DNTDDI_VERSION=0x0A000006 \
           -Wall -Wextra -Werror -Wno-unknown-pragmas -fno-exceptions -fno-rtti -fno-threadsafe-statics
# Without a fixed base the linker derives one from the output path, and no two builds would be the same.
LDFLAGS  = -shared -static -s -Wl,--dynamicbase,--nxcompat,--high-entropy-va,--no-insert-timestamp,--image-base,0x180000000
LIBS     = -lole32 -lshlwapi -lcredui -lsecur32 -ladvapi32 -luuid

$(OUT)/RawmoteUnlock.dll: RawmoteUnlock.cpp RawmoteUnlock.def version.rc Makefile
	@mkdir -p $(OUT) build
	$(CROSS)windres version.rc build/version.o
	$(CROSS)g++ $(CXXFLAGS) RawmoteUnlock.cpp build/version.o RawmoteUnlock.def $(LDFLAGS) $(LIBS) -o $@

clean:
	rm -rf build $(OUT)/RawmoteUnlock.dll
