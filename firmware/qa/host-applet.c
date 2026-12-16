/*
 * Invoke a firmware BusyBox applet from inside an isolated QEMU guest.
 * This host-side wrapper avoids changing the host's binfmt registrations.
 */
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int
main(int argc, char **argv)
{
	char *args[argc + 3];
	char *name = strrchr(argv[0], '/');
	args[0] = "/audit/qemu";
	args[1] = "/audit/busybox";
	args[2] = name ? name + 1 : argv[0];
	for (int i = 1; i <= argc; i++)
		args[i + 2] = argv[i];
	execv(args[0], args);
	perror("firmware BusyBox applet");
	return 127;
}
