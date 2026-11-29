/** English & Hindi UI strings for all 22 sidebar modules. */

export type Lang = 'en' | 'hi';

export interface NavItem {
  id: string;
  en: string;
  hi: string;
  group: 'create' | 'voice' | 'post' | 'train' | 'system';
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', en: 'Dashboard', hi: 'डैशबोर्ड', group: 'create' },
  { id: 'song_generator', en: 'AI Song Generator', hi: 'AI गीत जनरेटर', group: 'create' },
  { id: 'lyrics_generator', en: 'AI Lyrics Generator', hi: 'AI गीतकार', group: 'create' },
  { id: 'voice_cloning', en: 'Voice Cloning', hi: 'वॉइस क्लोनिंग', group: 'voice' },
  { id: 'voice_library', en: 'My Voice Library', hi: 'मेरी वॉइस लाइब्रेरी', group: 'voice' },
  { id: 'voiceover', en: 'AI Voiceover', hi: 'AI वॉइसओवर', group: 'voice' },
  { id: 'cover_songs', en: 'AI Cover Songs', hi: 'AI कवर गाने', group: 'voice' },
  { id: 'instrumental', en: 'Instrumental Generator', hi: 'इंस्ट्रूमेंटल जनरेटर', group: 'create' },
  { id: 'dubbing', en: 'AI Dubbing', hi: 'AI डबिंग', group: 'voice' },
  { id: 'separator', en: 'Audio Separator', hi: 'ऑडियो सेपरेटर', group: 'post' },
  { id: 'editor', en: 'Audio Editor', hi: 'ऑडियो एडिटर', group: 'post' },
  { id: 'mastering', en: 'Audio Mastering', hi: 'ऑडियो मास्टरिंग', group: 'post' },
  { id: 'training', en: 'Model Training Studio', hi: 'मॉडल ट्रेनिंग स्टूडियो', group: 'train' },
  { id: 'datasets', en: 'Dataset Manager', hi: 'डेटासेट मैनेजर', group: 'train' },
  { id: 'bulk_queue', en: 'Bulk Generation', hi: 'बल्क जनरेशन', group: 'create' },
  { id: 'lyrics_video', en: 'Lyrics Video Generator', hi: 'लिरिक्स वीडियो जनरेटर', group: 'post' },
  { id: 'projects', en: 'Project Library', hi: 'प्रोजेक्ट लाइब्रेरी', group: 'system' },
  { id: 'models', en: 'Model Manager', hi: 'मॉडल मैनेजर', group: 'system' },
  { id: 'downloads', en: 'Download Manager', hi: 'डाउनलोड मैनेजर', group: 'system' },
  { id: 'settings', en: 'Settings', hi: 'सेटिंग्स', group: 'system' },
  { id: 'monitor', en: 'System Monitor', hi: 'सिस्टम मॉनिटर', group: 'system' },
  { id: 'logs', en: 'Logs and Diagnostics', hi: 'लॉग्स और डायग्नोस्टिक्स', group: 'system' },
];
