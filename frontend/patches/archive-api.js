export class ArchiveApi {
  constructor(baseUrl = '/api') {
    this.baseUrl = baseUrl;
  }

  async getVendors() {
    const res = await fetch(`${this.baseUrl}/archives/vendors`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getFilesByVendor(vendor, page = 1, pageSize = 200) {
    const params = new URLSearchParams({ page, page_size: pageSize });
    if (vendor && vendor !== '全部') params.set('vendor', vendor);
    const res = await fetch(`${this.baseUrl}/archives/files-by-vendor?${params}`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getDiskInfo() {
    const res = await fetch(`${this.baseUrl}/system/disk`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async triggerScan() {
    const res = await fetch(`${this.baseUrl}/archives/scan`, { method: 'POST' });
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getScanStatus() {
    const res = await fetch(`${this.baseUrl}/archives/scan/status`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async loadToCache(data) {
    const res = await fetch(`${this.baseUrl}/cache-load`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getTaskStatus(taskId) {
    const res = await fetch(`${this.baseUrl}/tasks/${taskId}`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getTasks() {
    const res = await fetch(`${this.baseUrl}/tasks`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  async getRegistryStatus() {
    const res = await fetch(`${this.baseUrl}/system/registry-status`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
  }

  getDownloadUrl(fileId) {
    return `${this.baseUrl}/archives/download/${fileId}`;
  }

  getPullCommand(repo, tag) {
    if (!repo) return '';
    return `docker pull ${repo}:${tag || 'latest'}`;
  }
}
