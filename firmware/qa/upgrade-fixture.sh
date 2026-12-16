#!/bin/sh
# Run only inside the firmware audit chroot with simulated proc, sys and dev.
[ -f /audit/mock-hardware ] || exit 97
PATH=/bin:/sbin
export PATH
. /lib/functions.sh
. /lib/upgrade/common.sh
. /lib/upgrade/nand.sh
[ ! -r /lib/upgrade/be550.sh ] || . /lib/upgrade/be550.sh
. /lib/upgrade/platform.sh

record() {
	printf '%s\n' "$*" >> /audit/trace
}

deny() {
	record "forbidden $*"
	return 97
}

board_name() {
	printf '%s\n' tplink,archer-be550-v1
}

fw_printenv() {
	case "$2" in
	tp_boot_idx)
		[ "$FAULT" != env-read ] || return 5
		cat /audit/boot-selector
		;;
	rootfs_data_max) return 1 ;;
	*) deny "$@" ;;
	esac
}

fw_setenv() {
	record "selector $1 $2"
	[ "$1" = tp_boot_idx ] || return 90
	case "$FAULT" in
	env-write) return 5 ;;
	env-nochange) return 0 ;;
	esac
	printf '%s\n' "$2" > /audit/boot-selector
}

ubiattach() {
	local mtd
	case "$1" in
	-m) mtd="$2" ;;
	--mtdn=*) mtd="${1#*=}" ;;
	*) deny "$@"; return 97 ;;
	esac
	record "attach $mtd"
	[ "$mtd" = "$MOCK_TARGET_MTD" ] || { deny "$@"; return 97; }
	[ "$FAULT" != attach ] || return 5
	if [ "$FAULT" = format ] || [ "$FAULT" = blank ]; then
		[ -e /audit/formatted ] || return 5
	fi
	mkdir -p /sys/class/ubi/ubi1
	printf '%s\n' "$mtd" > /sys/class/ubi/ubi1/mtd_num
	: > /dev/ubi1
}

ubiformat() {
	record "format $1"
	[ "$1" = "/dev/mtd$MOCK_TARGET_MTD" ] || { deny "$@"; return 97; }
	[ "$FAULT" != attach ] && [ "$FAULT" != format ] || return 5
	: > /audit/formatted
}

ubirmvol() {
	local name vol
	[ "$1" = /dev/ubi1 ] || { deny "$@"; return 97; }
	case "$2" in
	-N) name="$3" ;;
	--name=*) name="${2#*=}" ;;
	*) deny "$@"; return 97 ;;
	esac
	record "remove $name"
	[ "$FAULT" != oem-remove ] || return 5
	vol="$(nand_find_volume ubi1 "$name")"
	[ -n "$vol" ] || return 5
	rm "/sys/class/ubi/$vol/name" "/dev/$vol" &&
		rmdir "/sys/class/ubi/$vol"
}

ubimkvol() {
	local id=0 name vol
	[ "$1" = /dev/ubi1 ] && [ "$2" = -N ] || { deny "$@"; return 97; }
	name="$3"
	record "create $name"
	[ "$FAULT:$name" != create:kernel ] || return 5
	[ -z "$(nand_find_volume ubi1 "$name")" ] || return 5
	while [ -d "/sys/class/ubi/ubi1_$id" ]; do
		id=$((id + 1))
	done
	vol="ubi1_$id"
	mkdir "/sys/class/ubi/$vol" || return 5
	printf '%s\n' "$name" > "/sys/class/ubi/$vol/name"
	: > "/dev/$vol"
}

ubiupdatevol() {
	local name vol="${1#/dev/}"
	case "$vol" in ubi1_*) ;; *) deny "$@"; return 97 ;; esac
	name="$(cat "/sys/class/ubi/$vol/name")" || return 5
	record "write $name"
	case "$FAULT:$name" in
	root-write:rootfs|kernel-write:kernel|both-write:rootfs|both-write:kernel)
		[ "$2" != -s ] || cat >/dev/null
		printf 'partial data' > "$1"
		return 5
		;;
	esac
	if [ "$2" = -s ]; then
		# The negative-control image streams its data on stdin.
		cat > "$1" || return 5
	else
		cp "$2" "$1" || return 5
	fi
	case "$FAULT:$name" in
	bad-root:rootfs|bad-kernel:kernel)
		printf 'corrupt' | dd of="$1" conv=notrunc 2>/dev/null || return 5
		;;
	short-root:rootfs)
		printf 'short read' > "$1" || return 5
		;;
	esac
}

head() {
	case "$3" in
	/dev/ubi1_*) record "readback $(cat "/sys/class/ubi/${3#/dev/}/name")" ;;
	esac
	command head "$@"
}

mount() {
	[ "$1 $2 $3 $4" = '-t ubifs /dev/ubi1_2 /tmp/new_root' ] || { deny "$@"; return 97; }
	record 'restore mount'
	[ "$FAULT" != restore-mount ]
}

umount() {
	case "$1" in
	-a) record 'cleanup umount' ;;
	/tmp/new_root)
		record 'restore unmount'
		[ "$FAULT" != restore-unmount ] || return 5
		mv /tmp/new_root/sysupgrade.tgz /audit/restored-config || return 5
		;;
	*) deny "$@"; return 97 ;;
	esac
}

sync() {
	record sync
	[ "$FAULT" != sync ]
}

reboot() { record "reboot $*"; return 0; }
mtd() { deny "$@"; }
nandwrite() { deny "$@"; }
ubidetach() { deny "$@"; }
ubiblock() { deny "$@"; }
mknod() { deny "$@"; }

case "$1" in
check) platform_check_image /tmp/test-image ;;
upgrade) platform_do_upgrade /tmp/test-image ;;
*) exit 96 ;;
esac
