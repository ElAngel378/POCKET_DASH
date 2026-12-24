#ifndef SGB_H
#define SGB_H
#ifdef SMS                      // (the credits, gg/tools/menusrc.py)
#define CONSOLE_NAME "MASTER SYSTEM"
#else
#define CONSOLE_NAME "GAME GEAR"
#endif
// no Super Game Boy here
#include <gbdk/platform.h>
#define sgb_present 0
#define sgb_frame()
#endif
