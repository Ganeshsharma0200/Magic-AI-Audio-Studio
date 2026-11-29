import React, { useEffect, useState } from 'react';
import { AudioPlayer } from './components/AudioPlayer';
import { api } from './lib/api';
import { Lang, NAV_ITEMS } from './lib/i18n';

const GENRES = [
  'Bollywood Romantic', 'Sad', 'Devotional', 'Bhajan', 'Punjabi', 'Hip-hop', 'Rap',
  'EDM', 'DJ', 'Pop', 'Rock', 'Classical', 'Lo-fi', 'Cinematic', 'Meditation', 'Kids songs', 'Folk',
];

export default function App() {
  const [active, setActive] = useState<string>('dashboard');
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [dark, setDark] = useState(true);
  const [lang, setLang] = useState<Lang>('en');
  const [navSearch, setNavSearch] = useState('');
  const [toast, setToast] = useState<{ type: 'info' | 'error'; text: string } | null>(null);

  const [hardware, setHardware] = useState<any>(null);
  const [models, setModels] = useState<any[]>([]);
  const [voices, setVoices] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [queuePaused, setQueuePaused] = useState(false);
  const [projects, setProjects] = useState<any[]>([]);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [trainSessions, setTrainSessions] = useState<any[]>([]);
  const [downloads, setDownloads] = useState<any[]>([]);
  const [settings, setSettings] = useState<Record<string, any>>({});
  const [logs, setLogs] = useState<{ filename: string; tail: string[] }[]>([]);
  const [presets, setPresets] = useState<Record<string, any>>({});
  const [lastAudioPath, setLastAudioPath] = useState<string>('');
  const [lastVideoPath, setLastVideoPath] = useState<string>('');

  // Song Generator state
  const [songMode, setSongMode] = useState<'simple' | 'advanced'>('simple');
  const [songPrompt, setSongPrompt] = useState('');
  const [songTitle, setSongTitle] = useState('');
  const [songLyrics, setSongLyrics] = useState('');
  const [songGenre, setSongGenre] = useState('Bollywood Romantic');
  const [songMood, setSongMood] = useState('Emotional');
  const [songLang, setSongLang] = useState('hi');
  const [songDuration, setSongDuration] = useState(90);
  const [songVoiceId, setSongVoiceId] = useState('');
  const [songBpm, setSongBpm] = useState('');
  const [songKey, setSongKey] = useState('');
  const [songSeed, setSongSeed] = useState('');

  // Voice Cloning state
  const [vcFile, setVcFile] = useState<File | null>(null);
  const [vcName, setVcName] = useState('');
  const [vcType, setVcType] = useState('both');
  const [vcLang, setVcLang] = useState('hi');
  const [vcDesc, setVcDesc] = useState('');
  const [vcAuth, setVcAuth] = useState(false);

  // Voiceover state
  const [voTitle, setVoTitle] = useState('Narration 01');
  const [voText, setVoText] = useState('');
  const [voVoiceId, setVoVoiceId] = useState('');
  const [voLang, setVoLang] = useState('hi');
  const [voExag, setVoExag] = useState(0.5);
  const [voSpeed, setVoSpeed] = useState(1.0);

  // Audio ops / Dubbing / Video shared uploaded file path
  const [uploadedPath, setUploadedPath] = useState('');
  const [masterPreset, setMasterPreset] = useState('music_streaming');
  const [editPitch, setEditPitch] = useState(0);
  const [editTempo, setEditTempo] = useState(1.0);
  const [editDenoise, setEditDenoise] = useState(false);
  const [editReverb, setEditReverb] = useState(false);
  const [videoAspect, setVideoAspect] = useState('16:9');
  const [videoRes, setVideoRes] = useState('1080p');
  const [videoArtist, setVideoArtist] = useState('');
  const [videoWatermark, setVideoWatermark] = useState('');

  // Dataset / Project / Training state
  const [newProjName, setNewProjName] = useState('');
  const [newDsName, setNewDsName] = useState('');
  const [newDsCat, setNewDsCat] = useState('singing_voice');
  const [trainName, setTrainName] = useState('');
  const [trainCat, setTrainCat] = useState('singing_rvc');
  const [trainDsId, setTrainDsId] = useState('');
  const [trainEpochs, setTrainEpochs] = useState(50);

  const notify = (text: string, type: 'info' | 'error' = 'info') => {
    setToast({ text, type });
    setTimeout(() => setToast(null), 5000);
  };

  const refreshAll = async () => {
    try {
      const [hw, md, vc, jb, pr, ds, tr, dl, st, ps] = await Promise.all([
        api.hardware(),
        api.listModels(),
        api.listVoices(),
        api.listJobs(),
        api.listProjects(),
        api.listDatasets(),
        api.listTrainingSessions(),
        api.listDownloads(),
        api.getSettings(),
        api.masteringPresets(),
      ]);
      setHardware(hw);
      setModels(md.models || []);
      setVoices(vc.voices || []);
      setJobs(jb.jobs || []);
      setQueuePaused(!!jb.paused);
      setProjects(pr.projects || []);
      setDatasets(ds.datasets || []);
      setTrainSessions(tr.sessions || []);
      setDownloads(dl.downloads || []);
      setSettings(st || {});
      setPresets(ps.presets || {});
    } catch (e: any) {
      notify(`Backend connection error: ${e.message}`, 'error');
    }
  };

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  useEffect(() => {
    refreshAll();
    const es = new EventSource('/api/events/stream');
    es.onmessage = () => {
      api.listJobs().then((jb) => {
        setJobs(jb.jobs || []);
        setQueuePaused(!!jb.paused);
      }).catch(() => {});
    };
    return () => es.close();
  }, []);

  const handleUpload = async (file: File, category: string) => {
    try {
      const res = await api.uploadFile(file, category);
      setUploadedPath(res.file_path);
      setLastAudioPath(res.file_path);
      notify(`Uploaded ${res.filename}`);
    } catch (e: any) {
      notify(e.message, 'error');
    }
  };

  const filteredNav = NAV_ITEMS.filter((n) =>
    `${n.en} ${n.hi}`.toLowerCase().includes(navSearch.toLowerCase()),
  );

  return (
    <div className="min-h-screen flex bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Collapsible Sidebar */}
      <aside className={`${sidebarOpen ? 'w-64' : 'w-16'} shrink-0 border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col transition-all`}>
        <div className="p-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          {sidebarOpen && <span className="font-bold text-sm tracking-tight text-indigo-500">Magic AI Audio Studio</span>}
          <button
            onClick={() => setSidebarOpen(!sidebarOpen)}
            className="px-2 py-1 text-xs rounded bg-slate-200 dark:bg-slate-800"
            title="Toggle Sidebar"
          >
            {sidebarOpen ? '◀' : '▶'}
          </button>
        </div>
        {sidebarOpen && (
          <div className="p-2">
            <input
              value={navSearch}
              onChange={(e) => setNavSearch(e.target.value)}
              placeholder={lang === 'hi' ? 'मॉड्यूल खोजें...' : 'Filter modules...'}
              className="w-full px-2.5 py-1.5 text-xs rounded bg-slate-100 dark:bg-slate-800 border border-slate-300 dark:border-slate-700"
            />
          </div>
        )}
        <nav className="flex-1 overflow-y-auto p-2 space-y-1">
          {filteredNav.map((item) => (
            <button
              key={item.id}
              onClick={() => {
                setActive(item.id);
                if (item.id === 'logs') api.logs().then((r) => setLogs(r.logs)).catch(() => {});
              }}
              className={`w-full text-left px-3 py-2 rounded-lg text-xs font-medium transition ${
                active === item.id
                  ? 'bg-indigo-600 text-white'
                  : 'hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300'
              }`}
            >
              {sidebarOpen ? (lang === 'hi' ? item.hi : item.en) : item.en.slice(0, 2).toUpperCase()}
            </button>
          ))}
        </nav>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col min-w-0">
        <header className="h-14 px-6 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between bg-white/80 dark:bg-slate-900/80 backdrop-blur">
          <div className="flex items-center gap-3">
            <h1 className="font-semibold text-base">
              {NAV_ITEMS.find((n) => n.id === active)?.[lang] || 'Studio'}
            </h1>
            {hardware?.hardware?.gpu && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                GPU: {hardware.hardware.gpu.available ? `${hardware.hardware.gpu.name} (${hardware.hardware.gpu.vram_total_gb} GB)` : 'CPU Mode'}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 text-xs">
            <button onClick={() => setLang(lang === 'en' ? 'hi' : 'en')} className="px-2.5 py-1 rounded bg-slate-200 dark:bg-slate-800">
              {lang === 'en' ? 'हिन्दी' : 'English'}
            </button>
            <button onClick={() => setDark(!dark)} className="px-2.5 py-1 rounded bg-slate-200 dark:bg-slate-800">
              {dark ? 'Light' : 'Dark'}
            </button>
            <button onClick={refreshAll} className="px-2.5 py-1 rounded bg-indigo-600 text-white">
              Refresh
            </button>
          </div>
        </header>

        {toast && (
          <div className={`mx-6 mt-4 px-4 py-2.5 rounded-lg text-sm ${toast.type === 'error' ? 'bg-red-900/80 text-red-100' : 'bg-indigo-900/80 text-indigo-100'}`}>
            {toast.text}
          </div>
        )}

        <div className="p-6 space-y-6 overflow-y-auto flex-1">
          {/* 1. DASHBOARD */}
          {active === 'dashboard' && (
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                <div className="text-xs text-slate-400">Saved Voice Profiles</div>
                <div className="text-2xl font-bold mt-1">{voices.length}</div>
              </div>
              <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                <div className="text-xs text-slate-400">Queued / Total Jobs</div>
                <div className="text-2xl font-bold mt-1">{jobs.filter((j) => j.status === 'queued').length} / {jobs.length}</div>
              </div>
              <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                <div className="text-xs text-slate-400">Installed Models</div>
                <div className="text-2xl font-bold mt-1">{models.filter((m) => m.runtime_status?.installed).length} / {models.length}</div>
              </div>
              <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                <div className="text-xs text-slate-400">Commercial Mode</div>
                <div className="text-2xl font-bold mt-1 text-emerald-400">{settings.commercial_mode ? 'ON' : 'OFF'}</div>
              </div>
            </div>
          )}

          {/* 2. AI SONG GENERATOR & 8. INSTRUMENTAL GENERATOR */}
          {(active === 'song_generator' || active === 'instrumental') && (
            <div className="max-w-4xl space-y-4">
              <div className="flex gap-2">
                <button onClick={() => setSongMode('simple')} className={`px-3 py-1.5 rounded text-xs font-medium ${songMode === 'simple' ? 'bg-indigo-600 text-white' : 'bg-slate-800'}`}>Simple Mode</button>
                <button onClick={() => setSongMode('advanced')} className={`px-3 py-1.5 rounded text-xs font-medium ${songMode === 'advanced' ? 'bg-indigo-600 text-white' : 'bg-slate-800'}`}>Advanced Mode</button>
              </div>
              <input value={songTitle} onChange={(e) => setSongTitle(e.target.value)} placeholder="Song Title" className="w-full px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm" />
              <textarea value={songPrompt} onChange={(e) => setSongPrompt(e.target.value)} rows={3} placeholder="Describe the song style, mood, instruments (e.g., 3-minute emotional Hindi romantic song with male vocals, piano, acoustic guitar)..." className="w-full px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm" />
              {active === 'song_generator' && (
                <textarea value={songLyrics} onChange={(e) => setSongLyrics(e.target.value)} rows={6} placeholder="[Verse 1] ... [Chorus] ..." className="w-full px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm font-mono" />
              )}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <select value={songGenre} onChange={(e) => setSongGenre(e.target.value)} className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs">
                  {GENRES.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
                <input value={songMood} onChange={(e) => setSongMood(e.target.value)} placeholder="Mood" className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs" />
                <input type="number" min={10} max={600} value={songDuration} onChange={(e) => setSongDuration(Number(e.target.value))} placeholder="Duration (sec)" className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs" />
                <select value={songVoiceId} onChange={(e) => setSongVoiceId(e.target.value)} className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs">
                  <option value="">Default AI Vocals</option>
                  {voices.map((v) => <option key={v.id} value={v.id}>{v.name} {v.has_singing_checkpoint ? '(RVC Ready)' : '(Speech Only)'}</option>)}
                </select>
              </div>
              {songMode === 'advanced' && (
                <div className="grid grid-cols-3 gap-3">
                  <input value={songBpm} onChange={(e) => setSongBpm(e.target.value)} placeholder="BPM (optional)" className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs" />
                  <input value={songKey} onChange={(e) => setSongKey(e.target.value)} placeholder="Musical Key (e.g. C minor)" className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs" />
                  <input value={songSeed} onChange={(e) => setSongSeed(e.target.value)} placeholder="Seed (optional)" className="px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-xs" />
                </div>
              )}
              <button
                onClick={async () => {
                  try {
                    const res = await api.generateSong({
                      mode: songMode,
                      prompt: songPrompt,
                      title: songTitle || 'Untitled Song',
                      lyrics: songLyrics,
                      genre: songGenre,
                      mood: songMood,
                      language: songLang,
                      duration_sec: songDuration,
                      voice_profile_id: songVoiceId || null,
                      bpm: songBpm ? Number(songBpm) : null,
                      musical_key: songKey,
                      seed: songSeed ? Number(songSeed) : null,
                      instrumental_only: active === 'instrumental',
                    });
                    notify(`Queued generation job ${res.job.id}`);
                    refreshAll();
                  } catch (e: any) {
                    notify(e.message, 'error');
                  }
                }}
                className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium text-sm"
              >
                {active === 'instrumental' ? 'Generate Instrumental (ACE-Step)' : 'Generate Song (ACE-Step)'}
              </button>
            </div>
          )}

          {/* 3. AI LYRICS GENERATOR */}
          {active === 'lyrics_generator' && (
            <div className="max-w-3xl space-y-4">
              <textarea value={songPrompt} onChange={(e) => setSongPrompt(e.target.value)} rows={3} placeholder="Enter song theme or story (Hindi, English, Punjabi, Hinglish, Bhajan, Rap)..." className="w-full px-3 py-2 rounded bg-white dark:bg-slate-900 border border-slate-700 text-sm" />
              <div className="flex gap-3">
                <select value={songLang} onChange={(e) => setSongLang(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs">
                  {['Hindi', 'English', 'Punjabi', 'Hinglish'].map((l) => <option key={l} value={l}>{l}</option>)}
                </select>
                <button
                  onClick={async () => {
                    try {
                      const res = await api.generateLyrics({ topic: songPrompt, language: songLang, genre: songGenre, mood: songMood });
                      setSongTitle(res.title || '');
                      setSongLyrics(res.lyrics || '');
                      notify('Lyrics generated via local Ollama LLM.');
                    } catch (e: any) {
                      notify(e.message, 'error');
                    }
                  }}
                  className="px-4 py-2 rounded bg-indigo-600 text-white text-xs font-medium"
                >
                  Generate Original Lyrics (Ollama)
                </button>
              </div>
              {songLyrics && <pre className="p-4 rounded-xl bg-slate-900 border border-slate-800 whitespace-pre-wrap text-sm">{songLyrics}</pre>}
            </div>
          )}

          {/* 4. VOICE CLONING */}
          {active === 'voice_cloning' && (
            <div className="max-w-2xl space-y-4">
              <input value={vcName} onChange={(e) => setVcName(e.target.value)} placeholder="Voice Profile Name (e.g., My Custom Singer)" className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm" />
              <div className="grid grid-cols-2 gap-3">
                <select value={vcType} onChange={(e) => setVcType(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs">
                  <option value="both">Speech & Singing</option>
                  <option value="speech">Speech Only</option>
                  <option value="singing">Singing Only</option>
                </select>
                <input value={vcLang} onChange={(e) => setVcLang(e.target.value)} placeholder="Preferred Language (hi, en)" className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs" />
              </div>
              <textarea value={vcDesc} onChange={(e) => setVcDesc(e.target.value)} rows={2} placeholder="Profile description..." className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm" />
              <input type="file" accept=".wav,.mp3,.flac,.m4a" onChange={(e) => setVcFile(e.target.files?.[0] || null)} className="block w-full text-xs" />
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={vcAuth} onChange={(e) => setVcAuth(e.target.checked)} />
                I confirm I own this voice recording or have explicit written authorization from the speaker.
              </label>
              <button
                onClick={async () => {
                  if (!vcFile || !vcName) return notify('Provide a name and audio file.', 'error');
                  const fd = new FormData();
                  fd.append('file', vcFile);
                  fd.append('name', vcName);
                  fd.append('voice_type', vcType);
                  fd.append('preferred_language', vcLang);
                  fd.append('description', vcDesc);
                  fd.append('authorization_confirmed', String(vcAuth));
                  try {
                    const res = await api.createVoice(fd);
                    setLastAudioPath(res.processed_audio_path || res.original_audio_path);
                    notify(`Saved persistent voice profile: ${res.name}`);
                    refreshAll();
                  } catch (e: any) {
                    notify(e.message, 'error');
                  }
                }}
                className="px-5 py-2.5 rounded-lg bg-indigo-600 text-white text-sm font-medium"
              >
                Preprocess & Save Voice Profile
              </button>
            </div>
          )}

          {/* 5. MY VOICE LIBRARY */}
          {active === 'voice_library' && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {voices.map((v) => (
                <div key={v.id} className="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="font-semibold">{v.name}</span>
                    <span className="text-xs px-2 py-0.5 rounded bg-slate-800">{v.voice_type} · {v.preferred_language}</span>
                  </div>
                  <div className="text-xs text-slate-400">{v.description || 'No description'}</div>
                  <div className="flex gap-2 text-xs pt-2">
                    <button onClick={() => setLastAudioPath(v.processed_audio_path || v.original_audio_path)} className="px-2.5 py-1 rounded bg-sky-700 text-white">Preview</button>
                    <button onClick={async () => { await api.duplicateVoice(v.id); refreshAll(); }} className="px-2.5 py-1 rounded bg-slate-800">Duplicate</button>
                    <a href={`/api/voices/${v.id}/export`} className="px-2.5 py-1 rounded bg-slate-800">Export ZIP</a>
                    <button onClick={async () => { await api.deleteVoice(v.id); refreshAll(); }} className="px-2.5 py-1 rounded bg-red-900/70 text-red-200">Delete</button>
                  </div>
                </div>
              ))}
              {voices.length === 0 && <p className="text-sm text-slate-400">No saved voice profiles yet. Create one in Voice Cloning.</p>}
            </div>
          )}

          {/* 6. AI VOICEOVER */}
          {active === 'voiceover' && (
            <div className="max-w-3xl space-y-4">
              <input value={voTitle} onChange={(e) => setVoTitle(e.target.value)} placeholder="Script Title" className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm" />
              <select value={voVoiceId} onChange={(e) => setVoVoiceId(e.target.value)} className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm">
                <option value="">Select Saved Voice Profile</option>
                {voices.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.preferred_language})</option>)}
              </select>
              <textarea value={voText} onChange={(e) => setVoText(e.target.value)} rows={6} placeholder="Enter narration or dialogue script (long scripts are automatically chunked and crossfaded)..." className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm" />
              <div className="grid grid-cols-3 gap-3 text-xs">
                <input value={voLang} onChange={(e) => setVoLang(e.target.value)} placeholder="Language (hi, en)" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                <input type="number" step="0.1" value={voExag} onChange={(e) => setVoExag(Number(e.target.value))} placeholder="Exaggeration" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                <input type="number" step="0.1" value={voSpeed} onChange={(e) => setVoSpeed(Number(e.target.value))} placeholder="Speed" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
              </div>
              <button
                onClick={async () => {
                  if (!voVoiceId || !voText) return notify('Select a voice profile and enter text.', 'error');
                  try {
                    const res = await api.generateVoiceover({ title: voTitle, text: voText, voice_profile_id: voVoiceId, language: voLang, exaggeration: voExag, speed: voSpeed });
                    notify(`Queued voiceover job ${res.job.id}`);
                    refreshAll();
                  } catch (e: any) {
                    notify(e.message, 'error');
                  }
                }}
                className="px-5 py-2.5 rounded-lg bg-indigo-600 text-white text-sm font-medium"
              >
                Generate Voiceover (Chatterbox)
              </button>
            </div>
          )}

          {/* 7. COVER SONGS / 9. DUBBING / 10. SEPARATOR / 11. EDITOR / 12. MASTERING / 16. LYRICS VIDEO */}
          {['cover_songs', 'dubbing', 'separator', 'editor', 'mastering', 'lyrics_video'].includes(active) && (
            <div className="max-w-3xl space-y-4">
              <div className="p-4 rounded-xl border border-dashed border-slate-700 bg-slate-900/50 space-y-2">
                <div className="text-xs font-medium text-slate-300">Upload Source Audio / Video</div>
                <input type="file" onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0], active)} className="text-xs" />
                <input value={uploadedPath} onChange={(e) => setUploadedPath(e.target.value)} placeholder="Or paste local workspace audio path..." className="w-full px-3 py-1.5 rounded bg-slate-950 border border-slate-800 text-xs" />
              </div>

              {active === 'separator' && (
                <button
                  onClick={async () => {
                    if (!uploadedPath) return notify('Upload an audio file first.', 'error');
                    const res = await api.separateAudio({ input_audio_path: uploadedPath, model_variant: 'htdemucs' });
                    notify(`Queued Demucs separation job ${res.job.id}`);
                    refreshAll();
                  }}
                  className="px-4 py-2 rounded bg-indigo-600 text-white text-sm"
                >
                  Separate 4 Stems (Vocals, Drums, Bass, Other)
                </button>
              )}

              {(active === 'cover_songs' || active === 'dubbing') && (
                <div className="space-y-3">
                  <select value={voVoiceId} onChange={(e) => setVoVoiceId(e.target.value)} className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm">
                    <option value="">Select Target Voice Profile</option>
                    {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
                  </select>
                  <button
                    onClick={async () => {
                      if (!uploadedPath || !voVoiceId) return notify('Upload media and pick a voice profile.', 'error');
                      const res = active === 'cover_songs'
                        ? await api.generateCover({ input_audio_path: uploadedPath, voice_profile_id: voVoiceId })
                        : await api.generateDubbing({ input_media_path: uploadedPath, voice_profile_id: voVoiceId, target_language: 'Hindi' });
                      notify(`Queued job ${res.job.id}`);
                      refreshAll();
                    }}
                    className="px-4 py-2 rounded bg-indigo-600 text-white text-sm"
                  >
                    {active === 'cover_songs' ? 'Generate AI Cover Song (Demucs + RVC)' : 'Run AI Dubbing Pipeline'}
                  </button>
                </div>
              )}

              {(active === 'editor' || active === 'mastering') && (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                    <select value={masterPreset} onChange={(e) => setMasterPreset(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700">
                      {Object.keys(presets).map((p) => <option key={p} value={p}>{p}</option>)}
                    </select>
                    <input type="number" value={editPitch} onChange={(e) => setEditPitch(Number(e.target.value))} placeholder="Pitch (semitones)" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                    <input type="number" step="0.05" value={editTempo} onChange={(e) => setEditTempo(Number(e.target.value))} placeholder="Tempo (1.0)" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                    <div className="flex items-center gap-3">
                      <label><input type="checkbox" checked={editDenoise} onChange={(e) => setEditDenoise(e.target.checked)} /> Denoise</label>
                      <label><input type="checkbox" checked={editReverb} onChange={(e) => setEditReverb(e.target.checked)} /> Reverb</label>
                    </div>
                  </div>
                  <button
                    onClick={async () => {
                      if (!uploadedPath) return notify('Upload an audio file first.', 'error');
                      try {
                        const res = await api.editAudio(uploadedPath, {
                          preset: masterPreset,
                          pitch_semitones: editPitch,
                          tempo: editTempo,
                          denoise: editDenoise,
                          reverb: editReverb,
                          limit: true,
                        });
                        setLastAudioPath(res.output_audio_path);
                        notify(`Mastered! LUFS: ${res.loudness_lufs}, True Peak: ${res.true_peak_db} dB`);
                      } catch (e: any) {
                        notify(e.message, 'error');
                      }
                    }}
                    className="px-4 py-2 rounded bg-emerald-600 text-white text-sm font-medium"
                  >
                    Apply Edits & Master Audio
                  </button>
                </div>
              )}

              {active === 'lyrics_video' && (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                    <select value={videoAspect} onChange={(e) => setVideoAspect(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700">
                      <option value="16:9">16:9 YouTube</option>
                      <option value="9:16">9:16 Vertical</option>
                      <option value="1:1">1:1 Square</option>
                    </select>
                    <select value={videoRes} onChange={(e) => setVideoRes(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700">
                      <option value="720p">720p</option>
                      <option value="1080p">1080p</option>
                      <option value="4k">4K</option>
                    </select>
                    <input value={videoArtist} onChange={(e) => setVideoArtist(e.target.value)} placeholder="Artist Name" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                    <input value={videoWatermark} onChange={(e) => setVideoWatermark(e.target.value)} placeholder="Watermark" className="px-3 py-2 rounded bg-slate-900 border border-slate-700" />
                  </div>
                  <textarea value={songLyrics} onChange={(e) => setSongLyrics(e.target.value)} rows={5} placeholder="Paste lyrics lines for animated word-highlighting..." className="w-full px-3 py-2 rounded bg-slate-900 border border-slate-700 text-sm" />
                  <button
                    onClick={async () => {
                      if (!uploadedPath) return notify('Upload an audio file first.', 'error');
                      try {
                        const res = await api.createLyricsVideo({
                          audio_path: uploadedPath,
                          lyrics: songLyrics,
                          title: songTitle || 'Lyrics Video',
                          artist: videoArtist,
                          watermark: videoWatermark,
                          aspect_ratio: videoAspect,
                          resolution: videoRes,
                        });
                        setLastVideoPath(res.output_path);
                        notify(`Rendered MP4 (${res.width}x${res.height}, ${res.video_codec})`);
                      } catch (e: any) {
                        notify(e.message, 'error');
                      }
                    }}
                    className="px-4 py-2 rounded bg-indigo-600 text-white text-sm font-medium"
                  >
                    Render Lyrics Video (MP4)
                  </button>
                  {lastVideoPath && (
                    <video controls src={api.streamUrl(lastVideoPath)} className="w-full max-h-96 rounded-xl border border-slate-800" />
                  )}
                </div>
              )}
            </div>
          )}

          {/* 13. MODEL TRAINING STUDIO */}
          {active === 'training' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3 max-w-4xl">
                <input value={trainName} onChange={(e) => setTrainName(e.target.value)} placeholder="Run Name" className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs" />
                <select value={trainCat} onChange={(e) => setTrainCat(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs">
                  <option value="singing_rvc">Singing Voice (RVC v2)</option>
                  <option value="music_lora">Music Style (ACE-Step LoRA/LoKr)</option>
                  <option value="speech_tts">Speech Fine-Tune (F5-TTS)</option>
                </select>
                <select value={trainDsId} onChange={(e) => setTrainDsId(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs">
                  <option value="">Select Dataset</option>
                  {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
                <input type="number" value={trainEpochs} onChange={(e) => setTrainEpochs(Number(e.target.value))} placeholder="Epochs" className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs" />
              </div>
              <button
                onClick={async () => {
                  if (!trainName || !trainDsId) return notify('Enter run name and select a dataset.', 'error');
                  await api.createTrainingSession({ name: trainName, category: trainCat, dataset_id: trainDsId, config: { epochs: trainEpochs } });
                  notify('Created training session.');
                  refreshAll();
                }}
                className="px-4 py-2 rounded bg-indigo-600 text-white text-xs font-medium"
              >
                Create Training Session
              </button>
              <div className="space-y-2">
                {trainSessions.map((s) => (
                  <div key={s.id} className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between text-xs">
                    <div>
                      <span className="font-semibold">{s.name}</span> ({s.category}) — Status: <span className="text-sky-400">{s.status}</span> · Epoch {s.current_epoch}/{s.total_epochs}
                      {s.error_message && <div className="text-red-400 mt-1">{s.error_message}</div>}
                    </div>
                    <div className="flex gap-2">
                      <button onClick={() => api.startTrainingSession(s.id).then(refreshAll).catch((e) => notify(e.message, 'error'))} className="px-2.5 py-1 rounded bg-emerald-700 text-white">Start</button>
                      <button onClick={() => api.stopTrainingSession(s.id).then(refreshAll)} className="px-2.5 py-1 rounded bg-red-800 text-white">Stop</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 14. DATASET MANAGER */}
          {active === 'datasets' && (
            <div className="space-y-4">
              <div className="flex gap-2 max-w-2xl">
                <input value={newDsName} onChange={(e) => setNewDsName(e.target.value)} placeholder="Dataset Name" className="flex-1 px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs" />
                <select value={newDsCat} onChange={(e) => setNewDsCat(e.target.value)} className="px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs">
                  <option value="singing_voice">Singing Voice</option>
                  <option value="speech">Speech</option>
                  <option value="music">Music</option>
                </select>
                <button onClick={async () => { if (!newDsName) return; await api.createDataset(newDsName, newDsCat, 'User Authorized', 'Local'); setNewDsName(''); refreshAll(); }} className="px-4 py-2 rounded bg-indigo-600 text-white text-xs">Create</button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {datasets.map((d) => (
                  <div key={d.id} className="p-4 rounded-xl bg-slate-900 border border-slate-800 text-xs space-y-2">
                    <div className="font-semibold text-sm">{d.name} ({d.category})</div>
                    <div className="text-slate-400">Files: {d.file_count} · Total Duration: {d.total_duration_sec}s · License: {d.license}</div>
                    <div className="flex gap-2">
                      <button onClick={() => api.analyzeDataset(d.id).then(refreshAll)} className="px-2.5 py-1 rounded bg-slate-800">Analyze</button>
                      <button onClick={() => api.splitDataset(d.id).then(() => notify('Train/Val/Test split generated.'))} className="px-2.5 py-1 rounded bg-slate-800">Split</button>
                      <button onClick={() => api.deleteDataset(d.id).then(refreshAll)} className="px-2.5 py-1 rounded bg-red-900/70 text-red-200">Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 15. BULK GENERATION QUEUE */}
          {active === 'bulk_queue' && (
            <div className="space-y-4">
              <div className="flex gap-2 text-xs">
                <button onClick={() => (queuePaused ? api.resumeQueue() : api.pauseQueue()).then(refreshAll)} className="px-3 py-1.5 rounded bg-indigo-600 text-white">
                  {queuePaused ? 'Resume Queue' : 'Pause Queue'}
                </button>
                <a href="/api/jobs/export/zip" className="px-3 py-1.5 rounded bg-emerald-700 text-white">Download Completed ZIP</a>
              </div>
              <div className="space-y-2">
                {jobs.map((j) => (
                  <div key={j.id} className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between text-xs">
                    <div className="space-y-1">
                      <div className="font-semibold">{j.project_name || j.job_type} <span className="text-slate-400">({j.id})</span></div>
                      <div className="text-slate-400">Status: <span className="text-sky-400">{j.status}</span> · Stage: {j.stage} · {j.progress_pct}%</div>
                      {j.error_message && <div className="text-red-400">{j.error_message}</div>}
                    </div>
                    <div className="flex gap-1.5">
                      {j.output_path && <button onClick={() => setLastAudioPath(j.output_path)} className="px-2 py-1 rounded bg-sky-700 text-white">Play</button>}
                      <button onClick={() => api.retryJob(j.id).then(refreshAll)} className="px-2 py-1 rounded bg-slate-800">Retry</button>
                      <button onClick={() => api.duplicateJob(j.id).then(refreshAll)} className="px-2 py-1 rounded bg-slate-800">Duplicate</button>
                      <button onClick={() => api.cancelJob(j.id).then(refreshAll)} className="px-2 py-1 rounded bg-red-900/70 text-red-200">Cancel</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 17. PROJECT LIBRARY */}
          {active === 'projects' && (
            <div className="space-y-4">
              <div className="flex gap-2 max-w-xl">
                <input value={newProjName} onChange={(e) => setNewProjName(e.target.value)} placeholder="New Project Name" className="flex-1 px-3 py-2 rounded bg-slate-900 border border-slate-700 text-xs" />
                <button onClick={async () => { if (!newProjName) return; await api.createProject(newProjName, '', 'song'); setNewProjName(''); refreshAll(); }} className="px-4 py-2 rounded bg-indigo-600 text-white text-xs">Create</button>
                <button onClick={async () => { const b = await api.backupDb(); notify(`DB Backup created: ${b.filename}`); }} className="px-4 py-2 rounded bg-slate-800 text-xs">Backup DB</button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {projects.map((p) => (
                  <div key={p.id} className="p-4 rounded-xl bg-slate-900 border border-slate-800 text-xs space-y-2">
                    <div className="font-semibold text-sm">{p.name}</div>
                    <div className="text-slate-400">{p.project_type} · {p.status}</div>
                    <div className="flex gap-2">
                      <button onClick={() => api.duplicateProject(p.id).then(refreshAll)} className="px-2 py-1 rounded bg-slate-800">Duplicate</button>
                      <button onClick={() => api.deleteProject(p.id).then(refreshAll)} className="px-2 py-1 rounded bg-red-900/70 text-red-200">Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 18. MODEL MANAGER */}
          {active === 'models' && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {models.map((m) => (
                <div key={m.id} className="p-4 rounded-xl bg-slate-900 border border-slate-800 text-xs space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="font-semibold text-sm">{m.name}</span>
                    <span className={`px-2 py-0.5 rounded ${m.runtime_status?.installed ? 'bg-emerald-900 text-emerald-200' : 'bg-amber-900/70 text-amber-200'}`}>
                      {m.runtime_status?.installed ? 'Installed' : 'Not Installed'}
                    </span>
                  </div>
                  <div className="text-slate-400">
                    Code: {m.license} · Weights: <span className={m.commercial_allowed ? 'text-emerald-400' : 'text-rose-400'}>{m.weights_license}</span> · VRAM ≥ {m.min_vram_gb} GB
                  </div>
                  <div className="text-slate-400">{m.notes}</div>
                </div>
              ))}
            </div>
          )}

          {/* 19. DOWNLOAD MANAGER */}
          {active === 'downloads' && (
            <div className="space-y-3">
              {downloads.map((d) => (
                <div key={d.id} className="p-3 rounded-lg bg-slate-900 border border-slate-800 text-xs flex justify-between items-center">
                  <div>
                    <div className="font-semibold">{d.model_id} — {d.status} ({d.progress_pct}%)</div>
                    <div className="text-slate-400">{d.source_url}</div>
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => api.pauseDownload(d.id).then(refreshAll)} className="px-2 py-1 rounded bg-slate-800">Pause</button>
                    <button onClick={() => api.resumeDownload(d.id).then(refreshAll)} className="px-2 py-1 rounded bg-indigo-600 text-white">Resume</button>
                    <button onClick={() => api.cancelDownload(d.id).then(refreshAll)} className="px-2 py-1 rounded bg-red-900/70">Cancel</button>
                  </div>
                </div>
              ))}
              {downloads.length === 0 && <p className="text-sm text-slate-400">No active model downloads. Run install.bat or download_models.py to fetch weights.</p>}
            </div>
          )}

          {/* 20. SETTINGS */}
          {active === 'settings' && (
            <div className="max-w-xl space-y-4 text-sm">
              <label className="flex items-center justify-between p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span>Commercial Mode (block CC-BY-NC weights)</span>
                <input
                  type="checkbox"
                  checked={!!settings.commercial_mode}
                  onChange={async (e) => {
                    const updated = await api.updateSettings({ commercial_mode: e.target.checked });
                    setSettings(updated);
                    notify('Settings saved.');
                  }}
                />
              </label>
              <label className="flex items-center justify-between p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span>Auto-unload Ollama LLM before audio GPU inference</span>
                <input
                  type="checkbox"
                  checked={!!settings.auto_unload_ollama}
                  onChange={async (e) => {
                    const updated = await api.updateSettings({ auto_unload_ollama: e.target.checked });
                    setSettings(updated);
                    notify('Settings saved.');
                  }}
                />
              </label>
            </div>
          )}

          {/* 21. SYSTEM MONITOR */}
          {active === 'monitor' && hardware && (
            <pre className="p-4 rounded-xl bg-slate-900 border border-slate-800 text-xs overflow-auto">
              {JSON.stringify(hardware, null, 2)}
            </pre>
          )}

          {/* 22. LOGS AND DIAGNOSTICS */}
          {active === 'logs' && (
            <div className="space-y-4">
              {logs.map((l) => (
                <div key={l.filename} className="p-4 rounded-xl bg-slate-900 border border-slate-800">
                  <div className="text-xs font-semibold mb-2">{l.filename}</div>
                  <pre className="text-xs text-slate-300 overflow-auto max-h-64">{l.tail.join('\n')}</pre>
                </div>
              ))}
            </div>
          )}

          {/* Persistent Bottom Audio Player when an output/preview is active */}
          {lastAudioPath && <AudioPlayer filePath={lastAudioPath} label={`Active Audio: ${lastAudioPath.split('/').pop()}`} />}
        </div>
      </main>
    </div>
  );
}
