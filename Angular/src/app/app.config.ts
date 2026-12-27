import { ApplicationConfig, provideBrowserGlobalErrorListeners, provideZoneChangeDetection, LOCALE_ID } from '@angular/core';
import { provideRouter, withRouterConfig } from '@angular/router';
import { providePrimeNG } from 'primeng/config';
import Aura from '@primeuix/themes/aura';
import { provideAnimationsAsync } from '@angular/platform-browser/animations/async';
import { registerLocaleData } from '@angular/common';
import localeHe from '@angular/common/locales/he';
import { provideHttpClient } from '@angular/common/http';

import { routes } from './app.routes';

// Register Hebrew locale
registerLocaleData(localeHe);

export const appConfig: ApplicationConfig = {
  providers: [
    provideAnimationsAsync(),
    provideBrowserGlobalErrorListeners(),
    provideZoneChangeDetection({ eventCoalescing: true }),
    // 'computed': staying on a page after "back" keeps the browser history as it was
    provideRouter(routes, withRouterConfig({ canceledNavigationResolution: 'computed' })),
    provideHttpClient(),
    { provide: LOCALE_ID, useValue: 'he-IL' },
    providePrimeNG({
      theme: {
        preset: Aura
      }
    })
  ]
};
