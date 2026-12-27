/* PID 1 for the diskless 6.12.123 QA guest. No shell, networking or disks. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

static int load(const char *file)
{
    int fd = open(file, O_RDONLY | O_CLOEXEC);
    if (fd < 0 || syscall(SYS_finit_module, fd, "", 0) != 0) {
        perror(file);
        return 1;
    }
    close(fd);
    return 0;
}

static int run(char *const argv[])
{
    int status;
    pid_t child = fork();
    if (child == 0) {
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(127);
    }
    return child < 0 || waitpid(child, &status, 0) != child ||
           !WIFEXITED(status) || WEXITSTATUS(status) != 0;
}

int main(void)
{
    struct utsname kernel;
    if (getpid() != 1 || uname(&kernel) || strcmp(kernel.release, "6.12.123_1"))
        return 1;
    if (mount("devtmpfs", "/dev", "devtmpfs", 0, NULL) ||
        mount("proc", "/proc", "proc", 0, NULL))
        return 1;
    int fd = open("/dev/console", O_RDWR);
    if (fd < 0)
        return 1;
    for (int i = 0; i < 3; i++)
        if (dup2(fd, i) < 0)
            return 1;
    setbuf(stdout, NULL);
    printf("Juniper test kernel %s\n", kernel.release);
    setenv("OPENSSL_ENGINES", "/engines", 1);
    setenv("OPENSSL_CONF", "/dev/null", 1);
    setenv("LD_LIBRARY_PATH", "/lib64", 1);
    int fail = load("/af_alg.ko") || load("/algif_skcipher.ko") ||
               run((char *[]) {"/afalgtest", NULL});
    printf("Juniper AF_ALG %s\n", fail ? "FAIL" : "PASS");
    reboot(RB_POWER_OFF);
    return 1;
}
