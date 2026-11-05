import { readFileSync } from 'node:fs';
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

const gcode = JSON.parse(
  readFileSync(new URL('./src/grammars/gcode.tmLanguage.json', import.meta.url), 'utf8'),
);

export default defineConfig({
  site: 'https://foci.rs',
  integrations: [
    starlight({
      title: 'FOCI',
      expressiveCode: { shiki: { langs: [gcode] } },
      description:
        'Field Oriented Control Interface — Klipper-compatible MCU firmware for TMC4671 FOC servo controllers.',
      logo: {
        light: './src/assets/foci-icon-light.svg',
        dark: './src/assets/foci-icon-dark.svg',
      },
      favicon: '/favicon.svg',
      head: [
        {
          tag: 'link',
          attrs: {
            rel: 'icon',
            type: 'image/png',
            sizes: '32x32',
            href: '/favicon-32.png',
          },
        },
        {
          tag: 'link',
          attrs: {
            rel: 'icon',
            type: 'image/png',
            sizes: '16x16',
            href: '/favicon-16.png',
          },
        },
      ],
      customCss: [
        '@fontsource/nunito/latin-400.css',
        '@fontsource/nunito/latin-400-italic.css',
        '@fontsource/nunito/latin-600.css',
        '@fontsource/nunito/latin-700.css',
        '@fontsource/nunito/latin-800.css',        '@fontsource/fira-code/latin-400.css',
        '@fontsource/fira-code/latin-500.css',
        './src/styles/custom.css',
      ],
      sidebar: [
        { label: 'Home', link: '/' },
        {
          label: 'Getting Started',
          items: [
            { label: 'Installation', slug: 'getting-started/installation' },
            { label: 'Configuration', slug: 'getting-started/configuration' },
            { label: 'Bring-up', slug: 'getting-started/bring-up' },
            { label: 'Tuning', slug: 'getting-started/tuning' },
            { label: 'Sensorless Homing', slug: 'getting-started/sensorless-homing' },
          ],
        },
        { label: 'Config Reference', slug: 'config-reference' },
        { label: 'G-Code Reference', slug: 'gcode-reference' },
        { label: 'Troubleshooting', slug: 'troubleshooting' },
      ],
    }),
  ],
});
