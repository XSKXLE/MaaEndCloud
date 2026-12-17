#include <dlfcn.h>
#include <iostream>

int main()
{
    void* module = dlopen(CLOUD_DEV_MODULE, RTLD_NOW | RTLD_LOCAL);
    if (!module) {
        std::cerr << dlerror() << '\n';
        return 1;
    }
    auto run = reinterpret_cast<int (*)()>(dlsym(module, "CloudDevRun"));
    if (!run) {
        std::cerr << dlerror() << '\n';
        dlclose(module);
        return 1;
    }
    const int result = run();
    dlclose(module);
    return result;
}
