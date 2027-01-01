/*
 * runtime_appimage.c — Runtime ELF64 ligero sin dependencia de libfuse2
 * para FDC-SKEMA AppImage Tipo 2 (SquashFS en offset 65536).
 *
 * Licencia: GNU GPLv3 — Copyright (c) 2026 FDC Electronics Software.
 */

#define _POSIX_C_SOURCE 200809L
#define _XOPEN_SOURCE 700

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#define OFFSET_SQUASHFS 65536
#ifndef VERSION_RUNTIME
#define VERSION_RUNTIME "0.2.2"
#endif

static int existe_en_path(const char *programa) {
    const char *path = getenv("PATH");
    if (!path || !*path) {
        return 0;
    }
    char *copia = strdup(path);
    if (!copia) {
        return 0;
    }
    int encontrado = 0;
    char *estado = NULL;
    for (char *dir = strtok_r(copia, ":", &estado); dir; dir = strtok_r(NULL, ":", &estado)) {
        char candidato[PATH_MAX];
        if (snprintf(candidato, sizeof(candidato), "%s/%s", dir, programa) < (int)sizeof(candidato)) {
            if (access(candidato, X_OK) == 0) {
                encontrado = 1;
                break;
            }
        }
    }
    free(copia);
    return encontrado;
}

static int crear_directorio_recursivo(const char *ruta, mode_t modo) {
    char buf[PATH_MAX];
    size_t len = strlen(ruta);
    if (len == 0 || len >= sizeof(buf)) {
        return -1;
    }
    memcpy(buf, ruta, len + 1);
    for (char *p = buf + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            if (mkdir(buf, modo) != 0 && errno != EEXIST) {
                return -1;
            }
            *p = '/';
        }
    }
    if (mkdir(buf, modo) != 0 && errno != EEXIST) {
        return -1;
    }
    return 0;
}

static int eliminar_recursivo(const char *ruta) {
    struct stat st;
    if (lstat(ruta, &st) != 0) {
        return 0;
    }
    if (!S_ISDIR(st.st_mode)) {
        return unlink(ruta);
    }
    DIR *dir = opendir(ruta);
    if (!dir) {
        return -1;
    }
    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL) {
        if (strcmp(ent->d_name, ".") == 0 || strcmp(ent->d_name, "..") == 0) {
            continue;
        }
        char hijo[PATH_MAX];
        if (snprintf(hijo, sizeof(hijo), "%s/%s", ruta, ent->d_name) < (int)sizeof(hijo)) {
            eliminar_recursivo(hijo);
        }
    }
    closedir(dir);
    return rmdir(ruta);
}

static int ejecutar_y_esperar(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) {
        return -1;
    }
    if (pid == 0) {
        execvp(argv[0], argv);
        _exit(127);
    }
    int estado = 0;
    while (waitpid(pid, &estado, 0) < 0) {
        if (errno != EINTR) {
            return -1;
        }
    }
    if (WIFEXITED(estado)) {
        return WEXITSTATUS(estado);
    }
    if (WIFSIGNALED(estado)) {
        return 128 + WTERMSIG(estado);
    }
    return 1;
}

static void limpiar_caches_antiguas(const char *dir_base, const char *nombre_actual) {
    DIR *dir = opendir(dir_base);
    if (!dir) {
        return;
    }
    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL) {
        if (strncmp(ent->d_name, "appimage-", 9) != 0) {
            continue;
        }
        if (strcmp(ent->d_name, nombre_actual) == 0) {
            continue;
        }
        char objetivo[PATH_MAX];
        if (snprintf(objetivo, sizeof(objetivo), "%s/%s", dir_base, ent->d_name) < (int)sizeof(objetivo)) {
            eliminar_recursivo(objetivo);
        }
    }
    closedir(dir);
}

static int obtener_dir_cache_base(char *salida, size_t tam) {
    const char *xdg_cache = getenv("XDG_CACHE_HOME");
    const char *home = getenv("HOME");
    if (xdg_cache && xdg_cache[0] == '/') {
        return snprintf(salida, tam, "%s/fdc-skema", xdg_cache) < (int)tam ? 0 : -1;
    }
    if (home && home[0] == '/') {
        return snprintf(salida, tam, "%s/.cache/fdc-skema", home) < (int)tam ? 0 : -1;
    }
    return snprintf(salida, tam, "/tmp/fdc-skema-cache-%lu", (unsigned long)getuid()) < (int)tam ? 0 : -1;
}

static int extraer_con_unsquashfs(const char *exe, const char *destino, int silencioso) {
    if (!existe_en_path("unsquashfs")) {
        fprintf(stderr, "FDC-SKEMA: se requiere 'unsquashfs' (paquete squashfs-tools) o 'squashfuse'.\n");
        return 127;
    }
    char offset_str[32];
    snprintf(offset_str, sizeof(offset_str), "%d", OFFSET_SQUASHFS);
    if (silencioso) {
        char *argv[] = {"unsquashfs", "-no-xattrs", "-no-progress", "-f", "-q", "-o", offset_str, "-d", (char *)destino, (char *)exe, NULL};
        return ejecutar_y_esperar(argv);
    }
    char *argv[] = {"unsquashfs", "-no-xattrs", "-f", "-o", offset_str, "-d", (char *)destino, (char *)exe, NULL};
    return ejecutar_y_esperar(argv);
}

static int ejecutar_con_squashfuse(const char *exe, const char *cwd, int argc, char **argv) {
    char base_mnt[PATH_MAX];
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    if (runtime && runtime[0] == '/') {
        snprintf(base_mnt, sizeof(base_mnt), "%s/fdc-skema-mnt-XXXXXX", runtime);
    } else {
        snprintf(base_mnt, sizeof(base_mnt), "/tmp/fdc-skema-mnt-%lu-XXXXXX", (unsigned long)getuid());
    }
    char *mnt = mkdtemp(base_mnt);
    if (!mnt) {
        return -1;
    }

    char opt_offset[64];
    snprintf(opt_offset, sizeof(opt_offset), "offset=%d", OFFSET_SQUASHFS);
    char *argv_mount[] = {"squashfuse", "-o", opt_offset, (char *)exe, mnt, NULL};
    if (ejecutar_y_esperar(argv_mount) != 0) {
        rmdir(mnt);
        return -1;
    }

    char apprun[PATH_MAX + 64];
    snprintf(apprun, sizeof(apprun), "%s/AppRun", mnt);

    char **argv_app = calloc((size_t)argc + 2, sizeof(char *));
    if (!argv_app) {
        if (existe_en_path("fusermount3")) {
            char *u[] = {"fusermount3", "-uz", mnt, NULL};
            ejecutar_y_esperar(u);
        } else if (existe_en_path("fusermount")) {
            char *u[] = {"fusermount", "-uz", mnt, NULL};
            ejecutar_y_esperar(u);
        }
        rmdir(mnt);
        return 1;
    }
    int k = 0;
    argv_app[k++] = apprun;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--appimage-extract-and-run") == 0) {
            continue;
        }
        argv_app[k++] = argv[i];
    }
    argv_app[k] = NULL;

    setenv("APPIMAGE", exe, 1);
    setenv("APPDIR", mnt, 1);
    if (cwd) {
        setenv("OWD", cwd, 1);
    }

    int rc = ejecutar_y_esperar(argv_app);
    free(argv_app);

    if (existe_en_path("fusermount3")) {
        char *u[] = {"fusermount3", "-uz", mnt, NULL};
        ejecutar_y_esperar(u);
    } else if (existe_en_path("fusermount")) {
        char *u[] = {"fusermount", "-uz", mnt, NULL};
        ejecutar_y_esperar(u);
    }
    rmdir(mnt);
    return rc;
}

int main(int argc, char **argv) {
    int forzar_extraccion = 0;
    const char *env_extract = getenv("APPIMAGE_EXTRACT_AND_RUN");
    if (env_extract && strcmp(env_extract, "1") == 0) {
        forzar_extraccion = 1;
    }

    char exe[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n <= 0) {
        perror("readlink(/proc/self/exe)");
        return 1;
    }
    exe[n] = '\0';

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--appimage-offset") == 0) {
            printf("%d\n", OFFSET_SQUASHFS);
            return 0;
        }
        if (strcmp(argv[i], "--appimage-version") == 0) {
            printf("FDC-SKEMA AppImage runtime %s\n", VERSION_RUNTIME);
            return 0;
        }
        if (strcmp(argv[i], "--appimage-help") == 0) {
            printf("Opciones del runtime AppImage de FDC-SKEMA:\n");
            printf("  --appimage-offset           Muestra el desplazamiento del SquashFS (%d)\n", OFFSET_SQUASHFS);
            printf("  --appimage-version          Muestra la versión del runtime\n");
            printf("  --appimage-extract          Extrae el contenido en ./squashfs-root\n");
            printf("  --appimage-extract-and-run  Ejecuta mediante caché extraída sin FUSE\n");
            return 0;
        }
        if (strcmp(argv[i], "--appimage-extract") == 0) {
            return extraer_con_unsquashfs(exe, "squashfs-root", 0);
        }
        if (strcmp(argv[i], "--appimage-extract-and-run") == 0) {
            forzar_extraccion = 1;
        }
    }

    char cwd_buf[PATH_MAX];
    const char *cwd = getcwd(cwd_buf, sizeof(cwd_buf));

    if (!forzar_extraccion && access("/dev/fuse", R_OK | W_OK) == 0 && existe_en_path("squashfuse")) {
        int rc_fuse = ejecutar_con_squashfuse(exe, cwd, argc, argv);
        if (rc_fuse >= 0) {
            return rc_fuse;
        }
    }

    struct stat st;
    if (stat(exe, &st) != 0) {
        perror("stat(APPIMAGE)");
        return 1;
    }

    char dir_base[PATH_MAX];
    if (obtener_dir_cache_base(dir_base, sizeof(dir_base)) != 0) {
        fprintf(stderr, "FDC-SKEMA: no se pudo determinar la carpeta de caché.\n");
        return 1;
    }
    if (crear_directorio_recursivo(dir_base, 0700) != 0) {
        perror("mkdir(cache)");
        return 1;
    }
    chmod(dir_base, 0700);

    char nombre_cache[256];
    snprintf(
        nombre_cache,
        sizeof(nombre_cache),
        "appimage-%s-%lld-%lld",
        VERSION_RUNTIME,
        (long long)st.st_size,
        (long long)st.st_mtime
    );

    char dir_cache[PATH_MAX];
    char marca_listo[PATH_MAX];
    if (snprintf(dir_cache, sizeof(dir_cache), "%s/%s", dir_base, nombre_cache) >= (int)sizeof(dir_cache) ||
        snprintf(marca_listo, sizeof(marca_listo), "%s/.listo", dir_cache) >= (int)sizeof(marca_listo)) {
        fprintf(stderr, "FDC-SKEMA: ruta de caché demasiado larga.\n");
        return 1;
    }

    if (access(marca_listo, F_OK) != 0) {
        limpiar_caches_antiguas(dir_base, nombre_cache);

        char dir_tmp[PATH_MAX + 64];
        char marca_tmp[PATH_MAX + 80];
        snprintf(dir_tmp, sizeof(dir_tmp), "%s.tmp-%ld", dir_cache, (long)getpid());
        eliminar_recursivo(dir_tmp);

        int rc_ext = extraer_con_unsquashfs(exe, dir_tmp, 1);
        if (rc_ext != 0) {
            eliminar_recursivo(dir_tmp);
            return rc_ext;
        }
        snprintf(marca_tmp, sizeof(marca_tmp), "%s/.listo", dir_tmp);
        int fd = open(marca_tmp, O_WRONLY | O_CREAT | O_TRUNC, 0600);
        if (fd >= 0) {
            close(fd);
        }
        if (rename(dir_tmp, dir_cache) != 0) {
            /* Otro proceso concurrente pudo completar la extracción */
            if (access(marca_listo, F_OK) != 0) {
                eliminar_recursivo(dir_tmp);
                perror("rename(cache)");
                return 1;
            }
            eliminar_recursivo(dir_tmp);
        }
    }

    char apprun[PATH_MAX + 64];
    snprintf(apprun, sizeof(apprun), "%s/AppRun", dir_cache);

    char **argv_app = calloc((size_t)argc + 2, sizeof(char *));
    if (!argv_app) {
        return 1;
    }
    int k = 0;
    argv_app[k++] = apprun;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--appimage-extract-and-run") == 0) {
            continue;
        }
        argv_app[k++] = argv[i];
    }
    argv_app[k] = NULL;

    setenv("APPIMAGE", exe, 1);
    setenv("APPDIR", dir_cache, 1);
    if (cwd) {
        setenv("OWD", cwd, 1);
    }

    execv(apprun, argv_app);
    perror("execv(AppRun)");
    free(argv_app);
    return 127;
}
