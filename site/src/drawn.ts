// SPDX-License-Identifier: GPL-3.0-or-later
// The site's own small drawings: its signs, and the made-up covers on the start page.
export const SIGNS = {
  find: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L20 20"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  look: '<circle cx="12" cy="12" r="8.2"/><path d="M12 3.8v16.4a8.2 8.2 0 0 0 0-16.4z" fill="currentColor"/>',
  install: '<path d="M12 4v10M8 10.5l4 4 4-4"/><path d="M4.5 15v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>',
  guide: '<path d="M12 6.8C10.2 5.2 7.6 4.6 4 4.8v13c3.6-.2 6.2.4 8 2 1.8-1.6 4.4-2.2 8-2v-13c-3.6-.2-6.2.4-8 2zM12 6.8v13"/>',
  faq: '<path d="M4.5 6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H12l-4.5 3.5v-3.5h-1a2 2 0 0 1-2-2z"/><path d="M10 8.7a2 2 0 1 1 2.7 1.9c-.5.2-.7.5-.7 1"/><path d="M12 13.7v.01"/>',
  api: '<path d="M8.5 7L4 12l4.5 5M15.5 7l4.5 5-4.5 5M13.4 5l-2.8 14"/>',
  folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
};

export const COVERS = [
  {
    title: 'Harbour Lights',
    artist: 'The Reeds',
    ground: '#173f5f',
    shapes: '<circle cx="138" cy="104" r="34" fill="#f6b042"/><path d="M0 128q25-12 50 0t50 0 50 0 50 0v72H0z" fill="#f7ead3" opacity=".9"/><path d="M0 154q25-12 50 0t50 0 50 0 50 0v46H0z" fill="#f6b042"/><path d="M42 120V58l10-12 10 12v62z" fill="#f7ead3"/>',
  },
  {
    title: 'Tin Kites',
    artist: 'Marram',
    ground: '#f2c14e',
    shapes: '<path d="M108 24l46 62-46 70-46-70z" fill="#c8402f"/><path d="M108 24v132L62 86z" fill="#273b4a"/>',
  },
  {
    title: 'Slow Weather',
    artist: 'The Paper Lanterns',
    ground: '#33455c',
    shapes: '<circle cx="60" cy="76" r="28" fill="#f8efe0" opacity=".85"/><path d="M0 140q50-52 100-14t100-22v96H0z" fill="#f0a868"/><path d="M0 172q60-34 120-10t80-10v48H0z" fill="#f8efe0"/>',
  },
];

/** What is said of the site in more than one place. */
export const REPOSITORY = 'https://github.com/gcarstoiu/gexis-curator';
