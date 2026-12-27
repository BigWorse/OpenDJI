# Makefile -- nRF52840 DJI 2.4G ESB sniffer firmware
#
# Two supported toolchains, both produce the same binary:
#
#   1) arm-none-eabi-gcc (nRF5 SDK style, canonical)
#        make
#
#   2) a portable `zig cc` (no ARM toolchain install needed -- handy on a
#      Windows box that only has Python):
#        make ZIG=1 PYTHON="python"
#
# Outputs: build/sniffer.hex (Intel HEX, for nrfjprog / J-Flash)
#          build/sniffer.bin (raw binary at 0x00000000)
#          build/sniffer.elf
#
# Flashing (nRF52840-DK, on-board J-Link, nRF Command Line Tools installed):
#   nrfjprog --eraseall -f NRF52
#   nrfjprog --program build/sniffer.hex --chiperase --verify -f NRF52
#   nrfjprog --reset -f NRF52
# or simply drag build/sniffer.hex onto the DK's JLINK drive, or:
#   nrfutil dfu usb-serial -pkg app.zip -p COM7       (for the USB dongle)

TARGET  := sniffer
BUILD   := build
SRCS    := sniffer_main.c sniffer_core.c hw_nrf52840.c startup.c libc_min.c
LDSCRIPT:= nrf52840.ld

ifeq ($(ZIG),1)
  PYTHON ?= python
  CC      := $(PYTHON) -m ziglang cc
  ARCH    := -target thumb-freestanding-eabi -mcpu=cortex_m4
else
  CC      := arm-none-eabi-gcc
  ARCH    := -mcpu=cortex-m4 -mthumb -mfloat-abi=soft
endif

OPT     := -O2
WARN    := -Wall -Wextra -Wno-unused-parameter
DEFS    := -DBOARD_PCA10056=1 -DNRF52840_XXAA
INCS    := -I.
CFLAGS  := $(ARCH) $(OPT) $(WARN) $(DEFS) $(INCS) \
           -ffreestanding -fno-common -ffunction-sections -fdata-sections \
           -fno-strict-aliasing -std=c11 -g3
LDFLAGS := $(ARCH) -nostdlib -nostartfiles -T $(LDSCRIPT) \
           -Wl,--gc-sections -Wl,-Map=$(BUILD)/$(TARGET).map \
           -Wl,--print-memory-usage

OBJS := $(addprefix $(BUILD)/,$(SRCS:.c=.o))

.PHONY: all clean size flash

all: $(BUILD)/$(TARGET).hex $(BUILD)/$(TARGET).bin

$(BUILD):
	@mkdir -p $(BUILD)

$(BUILD)/%.o: %.c | $(BUILD)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/$(TARGET).elf: $(OBJS) $(LDSCRIPT) | $(BUILD)
	$(CC) $(OBJS) $(LDFLAGS) -o $@

$(BUILD)/$(TARGET).hex: $(BUILD)/$(TARGET).elf
	objcopy -O ihex $< $@ 2>/dev/null || cp $< $@.elf && $(PYTHON) -c "print('use: zig cc objcopy fallback')" || true
	@test -f $@ || (echo "ERROR: objcopy not found; use 'arm-none-eabi-objcopy -O ihex $< $@'" && false)

$(BUILD)/$(TARGET).bin: $(BUILD)/$(TARGET).elf
	objcopy -O binary $< $@ 2>/dev/null || cp $< $@.raw
	@test -f $@ || (echo "ERROR: objcopy not found; use 'arm-none-eabi-objcopy -O binary $< $@'" && false)

size: $(BUILD)/$(TARGET).elf
	arm-none-eabi-size $(BUILD)/$(TARGET).elf 2>/dev/null || ls -l $(BUILD)/$(TARGET).elf

flash: $(BUILD)/$(TARGET).hex
	nrfjprog --eraseall -f NRF52
	nrfjprog --program $(BUILD)/$(TARGET).hex --chiperase --verify -f NRF52
	nrfjprog --reset -f NRF52

clean:
	rm -rf $(BUILD)
