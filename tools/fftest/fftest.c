// fftest <event dev> <strong 0-255> <weak 0-255> <ms>: plays one FF_RUMBLE effect, like Android's VibratorInputMapper does.
#include <fcntl.h>
#include <linux/input.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 5) { fprintf(stderr, "usage: %s /dev/input/eventN strong weak ms\n", argv[0]); return 2; }
    int fd = open(argv[1], O_RDWR);
    if (fd < 0) { perror("open"); return 1; }
    int strong = atoi(argv[2]), weak = atoi(argv[3]), ms = atoi(argv[4]);
    struct ff_effect e;
    memset(&e, 0, sizeof e);
    e.type = FF_RUMBLE;
    e.id = -1;
    e.u.rumble.strong_magnitude = strong * 0x101; // 0-255 -> 0-0xFFFF, as Android does
    e.u.rumble.weak_magnitude = weak * 0x101;
    e.replay.length = ms;
    if (ioctl(fd, EVIOCSFF, &e) < 0) { perror("EVIOCSFF"); return 1; }
    struct input_event ev;
    memset(&ev, 0, sizeof ev);
    ev.type = EV_FF;
    ev.code = e.id;
    ev.value = 1;
    if (write(fd, &ev, sizeof ev) != sizeof ev) { perror("play"); return 1; }
    usleep((ms + 100) * 1000); // closing the fd erases the effect, so wait it out
    close(fd);
    return 0;
}
