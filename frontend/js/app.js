/**
 * ClipperAI — Application Entry Point & Client-side Hash Router
 */

import { qs, qsa, on } from './utils/dom.js';
import * as UploadComponent from './components/upload.js';
import * as ProcessingComponent from './components/processing.js';
import * as ClipsComponent from './components/clips.js';
import * as EditorComponent from './components/editor.js';
import * as SettingsComponent from './components/settings.js';

let currentComponent = null;

// Route mappings
const routes = [
  {
    pattern: /^#upload\/?$/,
    name: 'upload',
    component: UploadComponent,
    getParams: () => ({})
  },
  {
    pattern: /^#processing\/([a-zA-Z0-9_-]+)\/?$/,
    name: 'processing',
    component: ProcessingComponent,
    getParams: (match) => ({ videoId: match[1] })
  },
  {
    pattern: /^#clips\/([a-zA-Z0-9_-]+)\/?$/,
    name: 'clips',
    component: ClipsComponent,
    getParams: (match) => ({ videoId: match[1] })
  },
  {
    pattern: /^#editor\/([a-zA-Z0-9_-]+)\/?$/,
    name: 'editor',
    component: EditorComponent,
    getParams: (match) => ({ clipId: match[1] })
  },
  {
    pattern: /^#settings\/?$/,
    name: 'settings',
    component: SettingsComponent,
    getParams: () => ({})
  }
];

/**
 * Navigate to a specific route hash
 * @param {string} hash
 */
export function navigateTo(hash) {
  if (window.location.hash !== hash) {
    window.location.hash = hash;
  } else {
    handleRoute();
  }
}

/**
 * Update the active state of navigation links in the header
 * @param {string} routeName
 */
function updateNavLinks(routeName) {
  qsa('.site-nav .nav-link').forEach(link => {
    const targetRoute = link.dataset.route;
    if (targetRoute === routeName) {
      link.classList.add('active');
    } else {
      link.classList.remove('active');
    }
  });
}

/**
 * Handle route changes and component mounting/unmounting
 */
async function handleRoute() {
  const hash = window.location.hash || '#upload';
  const mainContainer = qs('#mainContent');
  if (!mainContainer) return;

  let matchedRoute = null;
  let params = {};

  for (const route of routes) {
    const match = hash.match(route.pattern);
    if (match) {
      matchedRoute = route;
      params = route.getParams(match);
      break;
    }
  }

  // Fallback to #upload if unknown route
  if (!matchedRoute) {
    window.location.hash = '#upload';
    return;
  }

  // Unmount current active component
  if (currentComponent && typeof currentComponent.unmount === 'function') {
    try {
      currentComponent.unmount();
    } catch (err) {
      console.error('Error during component unmount:', err);
    }
  }

  // Update navbar links
  updateNavLinks(matchedRoute.name);

  // Mount new component
  currentComponent = matchedRoute.component;
  if (currentComponent && typeof currentComponent.mount === 'function') {
    try {
      mainContainer.innerHTML = '';
      window.scrollTo(0, 0);
      await currentComponent.mount(mainContainer, params);
    } catch (err) {
      console.error(`Error mounting route ${matchedRoute.name}:`, err);
    }
  }
}

/**
 * Initialize application shell layout
 */
function initLayout() {
  const appContainer = qs('#app');
  if (!appContainer) return;

  appContainer.innerHTML = `
    <!-- Top Glassmorphism Navigation Bar -->
    <header class="site-header">
      <div class="site-brand" id="brandLogo" role="button" tabindex="0">
        <span class="brand-icon">✨</span>
        <span class="brand-title">Clipper<span class="accent">AI</span></span>
        <span class="brand-badge">SaaS</span>
      </div>

      <nav class="site-nav" aria-label="Main Navigation">
        <a class="nav-link" data-route="upload" href="#upload">
          <span class="nav-icon">📤</span>
          <span>Upload</span>
        </a>
        <a class="nav-link" data-route="settings" href="#settings">
          <span class="nav-icon">⚙️</span>
          <span>Settings</span>
        </a>
      </nav>
    </header>

    <!-- Main Dynamic Page Content Container -->
    <main class="main-content" id="mainContent" role="main"></main>
  `;

  // Brand click takes user to #upload
  const brandLogo = qs('#brandLogo');
  if (brandLogo) {
    brandLogo.addEventListener('click', () => navigateTo('#upload'));
  }
}

/**
 * Bootstrap the application
 */
function init() {
  initLayout();

  // Listen to hash changes
  window.addEventListener('hashchange', handleRoute);

  // Route initial page
  if (!window.location.hash) {
    window.location.hash = '#upload';
  } else {
    handleRoute();
  }
}

// Start application once DOM is loaded
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
