/* Starts the Tesseract.js worker, but serves the English language data from
   lang/eng-traineddata.js (base64 inside a script) instead of downloading
   eng.traineddata.gz, because the page's host can't serve .gz files. */
importScripts('../lang/eng-traineddata.js');
const realFetch = self.fetch.bind(self);
self.fetch = (url, opts) => {
  if (String(url).includes('eng.traineddata')) {
    const bin = atob(self.ENG_TRAINEDDATA_B64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return Promise.resolve(new Response(bytes));
  }
  return realFetch(url, opts);
};
importScripts('worker.min.js');
