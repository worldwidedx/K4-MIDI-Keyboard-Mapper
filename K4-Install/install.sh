#!/bin/bash
set -Eeuo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
usage() {
    echo "Usage: bash install.sh [--target /dev/sdXN] [--midi /dev/snd/midiC2D0] [--keyboard /dev/input/eventN] [--no-reboot]"
}
[[ ${1:-} != --help ]] || { usage; exit 0; }
[[ -s "$here/update-public.pem" ]] || { echo "Pair this installer on your computer first. See README.txt."; exit 1; }
(( EUID == 0 )) || { echo "Run from the root console of SystemRescue."; exit 1; }
if [[ ${K4_PRIVATE_MOUNT_NS:-} != "$$" ]]; then
    exec unshare --mount --propagation private bash -c 'export K4_PRIVATE_MOUNT_NS=$$; exec bash "$@"' bash "$here/install.sh" "$@"
fi
target= keyboard= midi= reboot_after=1
while (($#)); do
    case "$1" in
        --target) target=${2:?}; shift 2;;
        --midi) midi=${2:?}; shift 2;;
        --keyboard) keyboard=${2:?}; shift 2;;
        --no-reboot) reboot_after=0; shift;;
        *) usage; exit 2;;
    esac
done
die() { echo "$*" >&2; exit 1; }
tmp=$(mktemp -d)
root=$tmp/root
mkdir "$root"
cleanup() {
    if mountpoint -q "$root"; then umount -R "$root" || return 1; fi
    rmdir "$root" "$tmp"
}
trap 'cleanup' EXIT
lsblk -e 7 -o PATH,TYPE,SIZE,FSTYPE,MODEL,TRAN,RM,MOUNTPOINTS
options=$(lsblk --json --tree --bytes -o PATH,TYPE,SIZE,FSTYPE,TRAN,RM,RO,MOUNTPOINTS |
    python3 -B "$here/target_partitions.py")
[[ -n $options ]] || die "No available internal ext4 partition. Check the disk list above."
declare -A eligible=()
largest= suggested=
while read -r size path; do
    eligible["$path"]=1
    if [[ -z $largest ]]; then largest=$size; suggested=$path
    elif [[ $size == "$largest" ]]; then suggested=
    fi
done <<< "$options"
if [[ -n $suggested ]]; then
    echo "Likely K4 root: $suggested (largest available internal ext4 partition)."
else
    echo "Several partitions tie for largest. Review the disk list before choosing."
fi
explicit=$target
while true; do
    if [[ -z $target ]]; then
        read -r -p "Type the target partition path, or q to cancel: " target || die "Cancelled."
        [[ $target != q ]] || die "Cancelled."
    fi
    dev=$(readlink -e -- "$target") || dev=
    reason=
    if [[ -z $dev || -z ${eligible[$dev]:-} ]]; then
        reason="Choose an available internal ext4 partition from the disk list."
    elif ! mount -t ext4 -o ro,noload "$dev" "$root"; then
        reason="Could not open $dev read-only."
    elif [[ ! -x $root/usr/sbin/ksrv || ! -x $root/usr/sbin/kui || ! -f $root/etc/passwd || ! -s $root/etc/hostname || ! -f $root/etc/fstab ]]; then
        reason="Missing expected Elecraft K4 system files on $dev."
    elif ! awk '$1 !~ /^#/ && ($2 ~ /^\/(opt|etc|usr)(\/|$)/) { bad=1 } END { exit bad }' "$root/etc/fstab"; then
        reason="Separate application or system filesystem on $dev is unsupported."
    else
        break
    fi
    if mountpoint -q "$root"; then umount "$root"; fi
    [[ -z $explicit ]] || die "$reason"
    echo "$reason" >&2
    target=
done
printf 'Target hostname: '; cat "$root/etc/hostname"
printf 'Type INSTALL %s to install on this partition: ' "$dev"
IFS= read -r answer
[[ $answer == "INSTALL $dev" ]] || die "Cancelled before writing."
umount "$root"
mount -t ext4 "$dev" "$root"
for dir in dev proc sys; do mount --rbind "/$dir" "$root/$dir"; mount --make-rslave "$root/$dir"; done
mount -t tmpfs -o mode=0755,nosuid,nodev tmpfs "$root/run"
stage="$root/run/k4-installer"
mkdir -m 755 "$stage"
for file in offline.py devices.py profile.json k4-mapper.service bridge.py updater.py update-public.pem; do install -m 0644 "$here/$file" "$stage/$file"; done
for kind in midi keyboard; do
    node=${!kind}
    if [[ -n $node ]]; then
        python3 -B -c 'import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from devices import identify_device; print(identify_device(sys.argv[3],sys.argv[2])[1],end="")' "$stage" "$kind" "$node" > "$stage/$kind.rules"
    fi
done
if [[ -n $keyboard ]]; then
    python3 -B -c 'import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from devices import seed_keyboard; seed_keyboard(Path(sys.argv[1]) / "profile.json", sys.argv[2])' "$stage" "$keyboard"
fi
chroot "$root" /usr/bin/python3 -B /run/k4-installer/offline.py
sync -f "$root"
cleanup
trap - EXIT
echo "Installed and unmounted $dev."
if (( reboot_after )); then
    echo "Rebooting. Select the internal K4 disk at boot."
    systemctl reboot
fi
