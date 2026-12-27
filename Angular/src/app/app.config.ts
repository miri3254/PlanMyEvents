import { ApplicationConfig, provideBrowserGlobalErrorListeners, provideZoneChangeDetection, LOCALE_ID } from '@angular/core';
import { provideRouter, withRouterConfig } from '@angular/router';
import { providePrimeNG } from 'primeng/config';
import { definePreset } from '@primeuix/themes';
import Aura from '@primeuix/themes/aura';
import { provideAnimationsAsync } from '@angular/platform-browser/animations/async';
import { registerLocaleData } from '@angular/common';
import localeHe from '@angular/common/locales/he';
import { provideHttpClient } from '@angular/common/http';

import { routes } from './app.routes';

// Register Hebrew locale
registerLocaleData(localeHe);

// One accent for the whole app: PrimeNG's own primary is orange too, not Aura's green.
const shade = (n: number) => `{orange.${n}}`;
const AppPreset = definePreset(Aura, {
  semantic: {
    primary: Object.fromEntries([50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950].map((n) => [n, shade(n)]))
  }
});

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
        preset: AppPreset,
        // follow the app's own theme switch, not the computer's setting
        options: { darkModeSelector: '[data-theme="dark"]' }
      }
    })
  ]
};
