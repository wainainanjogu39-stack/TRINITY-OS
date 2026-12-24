# TRINITY native kernel. `make` builds build/trinity-native.img; `make test` runs host unit tests;
# `make qemu-test` boots the self-test build under QEMU (needs qemu-system-x86_64).
CC ?= gcc
LD ?= ld
B := build
KFLAGS := -std=gnu11 -ffreestanding -fno-pic -fno-pie -fno-stack-protector -fno-common -mno-red-zone -mgeneral-regs-only \
          -fno-asynchronous-unwind-tables -O2 -Wall -Wextra -Werror -I. $(EXTRA)
UFLAGS := -mcmodel=large -ffreestanding -fno-pic -fno-pie -fno-stack-protector -mno-red-zone -mgeneral-regs-only -O2 -Wall -Wextra -Werror
CSRC := $(wildcard mm/*.c sched/*.c kernel/*.c dev/*.c fs/*.c net/*.c security/*.c lib/*.c arch/x86_64/*.c)
SSRC := arch/x86_64/boot.S arch/x86_64/isr.S arch/x86_64/context.S
OBJ  := $(patsubst %.c,$(B)/%.o,$(CSRC)) $(patsubst %.S,$(B)/%.o,$(SSRC)) $(B)/initramfs.o

all: $(B)/trinity-native.img
$(B)/%.o: %.c ; @mkdir -p $(dir $@); $(CC) $(KFLAGS) -c $< -o $@
$(B)/%.o: %.S ; @mkdir -p $(dir $@); $(CC) $(KFLAGS) -c $< -o $@
$(B)/initramfs.o: $(B)/initramfs.c ; $(CC) $(KFLAGS) -Wno-error -c $< -o $@

$(B)/user/%.elf: userland/init/%.c userland/init/trinity.h userland/user.ld
	@mkdir -p $(dir $@); $(CC) $(UFLAGS) -nostdlib -static -no-pie -Wl,--build-id=none -z max-page-size=4096 -T userland/user.ld $< -o $@
$(B)/initramfs.c: $(B)/user/init.elf $(B)/user/crash.elf tools/mkinitramfs.py
	@printf 'TRINITY native kernel\nWelcome.\n' > $(B)/motd
	python3 tools/mkinitramfs.py $@ bin/init=$(B)/user/init.elf bin/crash=$(B)/user/crash.elf etc/motd=$(B)/motd
$(B)/kernel.elf: $(OBJ) linker.ld
	$(LD) -nostdlib -static -z max-page-size=4096 --build-id=none -T linker.ld $(OBJ) -o $@
$(B)/kernel.bin: $(B)/kernel.elf ; objcopy -O binary $< $@
$(B)/trinity-native.img: $(B)/kernel.bin boot/mbr.S tools/mkimage.py
	python3 tools/mkimage.py boot/mbr.S $(B)/kernel.bin $@ $(CC) $(LD)

test: ; tests/unit/run.sh $(B)/host
qemu-test: ; $(MAKE) clean && $(MAKE) EXTRA=-DKSELFTEST && tests/qemu/run.sh $(B)/trinity-native.img
run: $(B)/trinity-native.img ; qemu-system-x86_64 -drive format=raw,file=$< -serial stdio -m 128
clean: ; rm -rf $(B)
.PHONY: all test qemu-test run clean
