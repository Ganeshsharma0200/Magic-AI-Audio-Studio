/** Typed REST & SSE API client for Magic AI Audio Studio backend. */

const API_BASE = '';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers || {}),
    },
  });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      msg = data.detail || JSON.stringify(data);
    } catch {
      msg = await resp.text();
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; app: string; version: string }>('/api/health'),
  hardware: () => request<any>('/api/system/hardware'),
  logs: () => request<{ logs: { filename: string; tail: string[] }[] }>('/api/system/logs'),
  getSettings: () => request<Record<string, any>>('/api/settings'),
  updateSettings: (updates: Record<string, any>) =>
    request<Record<string, any>>('/api/settings', { method: 'PUT', body: JSON.stringify({ updates }) }),

  listProjects: (search = '') => request<{ projects: any[] }>(`/api/projects?search=${encodeURIComponent(search)}`),
  createProject: (name: string, description: string, project_type: string) =>
    request<any>('/api/projects', { method: 'POST', body: JSON.stringify({ name, description, project_type }) }),
  deleteProject: (id: string) => request<any>(`/api/projects/${id}`, { method: 'DELETE' }),
  duplicateProject: (id: string) => request<any>(`/api/projects/${id}/duplicate`, { method: 'POST' }),
  backupDb: () => request<any>('/api/database/backup', { method: 'POST' }),

  listVoices: (search = '') => request<{ voices: any[] }>(`/api/voices?search=${encodeURIComponent(search)}`),
  createVoice: (formData: FormData) => request<any>('/api/voices', { method: 'POST', body: formData }),
  duplicateVoice: (id: string) => request<any>(`/api/voices/${id}/duplicate`, { method: 'POST' }),
  deleteVoice: (id: string) => request<any>(`/api/voices/${id}`, { method: 'DELETE' }),

  uploadFile: (file: File, category = 'general') => {
    const fd = new FormData();
    fd.append('file', file);
    return request<{ file_path: string; filename: string; size_bytes: number; audio_info?: any }>(
      `/api/upload?category=${encodeURIComponent(category)}`,
      { method: 'POST', body: fd },
    );
  },

  streamUrl: (filePath: string) => `/api/files/stream?path=${encodeURIComponent(filePath)}`,

  generateSong: (payload: Record<string, any>) =>
    request<any>('/api/songs/generate', { method: 'POST', body: JSON.stringify(payload) }),
  listSongs: () => request<{ songs: any[] }>('/api/songs'),
  generateLyrics: (payload: Record<string, any>) =>
    request<any>('/api/lyrics/generate', { method: 'POST', body: JSON.stringify(payload) }),
  generateVoiceover: (payload: Record<string, any>) =>
    request<any>('/api/voiceover/generate', { method: 'POST', body: JSON.stringify(payload) }),
  separateAudio: (payload: Record<string, any>) =>
    request<any>('/api/separate', { method: 'POST', body: JSON.stringify(payload) }),
  generateCover: (payload: Record<string, any>) =>
    request<any>('/api/covers/generate', { method: 'POST', body: JSON.stringify(payload) }),
  generateDubbing: (payload: Record<string, any>) =>
    request<any>('/api/dubbing/generate', { method: 'POST', body: JSON.stringify(payload) }),

  masteringPresets: () => request<{ presets: Record<string, any> }>('/api/audio/presets'),
  editAudio: (source_audio_path: string, operations: Record<string, any>) =>
    request<any>('/api/audio/edit', { method: 'POST', body: JSON.stringify({ source_audio_path, operations }) }),
  exportAudio: (source_audio_path: string, output_format: string) =>
    request<any>('/api/audio/export', { method: 'POST', body: JSON.stringify({ source_audio_path, output_format }) }),
  createLyricsVideo: (payload: Record<string, any>) =>
    request<any>('/api/video/lyrics', { method: 'POST', body: JSON.stringify(payload) }),

  listDatasets: () => request<{ datasets: any[] }>('/api/datasets'),
  createDataset: (name: string, category: string, license: string, provenance: string) =>
    request<any>('/api/datasets', { method: 'POST', body: JSON.stringify({ name, category, license, provenance }) }),
  analyzeDataset: (id: string) => request<any>(`/api/datasets/${id}/analyze`, { method: 'POST' }),
  splitDataset: (id: string) => request<any>(`/api/datasets/${id}/split`, { method: 'POST' }),
  deleteDataset: (id: string) => request<any>(`/api/datasets/${id}`, { method: 'DELETE' }),

  trainingCapabilities: () => request<{ capabilities: Record<string, any> }>('/api/training/capabilities'),
  listTrainingSessions: () => request<{ sessions: any[] }>('/api/training/sessions'),
  createTrainingSession: (payload: Record<string, any>) =>
    request<any>('/api/training/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  startTrainingSession: (id: string) => request<any>(`/api/training/sessions/${id}/start`, { method: 'POST' }),
  stopTrainingSession: (id: string) => request<any>(`/api/training/sessions/${id}/stop`, { method: 'POST' }),

  listJobs: () => request<{ paused: boolean; jobs: any[] }>('/api/jobs'),
  enqueueBatch: (jobs: any[]) => request<any>('/api/jobs/batch', { method: 'POST', body: JSON.stringify({ jobs }) }),
  pauseQueue: () => request<any>('/api/jobs/queue/pause', { method: 'POST' }),
  resumeQueue: () => request<any>('/api/jobs/queue/resume', { method: 'POST' }),
  cancelJob: (id: string) => request<any>(`/api/jobs/${id}/cancel`, { method: 'POST' }),
  retryJob: (id: string) => request<any>(`/api/jobs/${id}/retry`, { method: 'POST' }),
  skipJob: (id: string) => request<any>(`/api/jobs/${id}/skip`, { method: 'POST' }),
  duplicateJob: (id: string) => request<any>(`/api/jobs/${id}/duplicate`, { method: 'POST' }),

  listModels: () => request<{ install_modes: Record<string, string[]>; models: any[] }>('/api/models'),
  deleteModel: (id: string) => request<any>(`/api/models/${id}`, { method: 'DELETE' }),
  listDownloads: () => request<{ downloads: any[]; storage: any }>('/api/downloads'),
  pauseDownload: (id: string) => request<any>(`/api/downloads/${id}/pause`, { method: 'POST' }),
  resumeDownload: (id: string) => request<any>(`/api/downloads/${id}/resume`, { method: 'POST' }),
  cancelDownload: (id: string) => request<any>(`/api/downloads/${id}/cancel`, { method: 'POST' }),
};
