/* Audio helpers moved out of App.js so the chat view owns the voice UX and the
   app shell stays about layout/navigation.  Pure functions, no React. */

export async function convertToWavBase64(blob) {
  const arrayBuffer = await blob.arrayBuffer();
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const audioCtx = new AudioCtx();
  try {
    const audioBuffer = await audioCtx.decodeAudioData(arrayBuffer.slice(0));
    const wav = encodeWav(audioBuffer);
    const bytes = new Uint8Array(wav);
    let binary = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return `data:audio/wav;base64,${btoa(binary)}`;
  } finally {
    try {
      audioCtx.close();
    } catch (_e) {
      /* ignore */
    }
  }
}

export function encodeWav(audioBuffer) {
  const numChannels = audioBuffer.numberOfChannels;
  const sampleRate = audioBuffer.sampleRate;
  const length = audioBuffer.length * numChannels;
  const buffer = new ArrayBuffer(44 + length * 2);
  const view = new DataView(buffer);
  const writeStr = (off, str) => {
    for (let i = 0; i < str.length; i += 1) view.setUint8(off + i, str.charCodeAt(i));
  };
  let offset = 0;
  writeStr(offset, 'RIFF'); offset += 4;
  view.setUint32(offset, 36 + length * 2, true); offset += 4;
  writeStr(offset, 'WAVE'); offset += 4;
  writeStr(offset, 'fmt '); offset += 4;
  view.setUint32(offset, 16, true); offset += 4;
  view.setUint16(offset, 1, true); offset += 2;
  view.setUint16(offset, numChannels, true); offset += 2;
  view.setUint32(offset, sampleRate, true); offset += 4;
  view.setUint32(offset, sampleRate * numChannels * 2, true); offset += 4;
  view.setUint16(offset, numChannels * 2, true); offset += 2;
  view.setUint16(offset, 16, true); offset += 2;
  writeStr(offset, 'data'); offset += 4;
  view.setUint32(offset, length * 2, true); offset += 4;
  const channelData = [];
  for (let c = 0; c < numChannels; c += 1) channelData.push(audioBuffer.getChannelData(c));
  for (let i = 0; i < audioBuffer.length; i += 1) {
    for (let c = 0; c < numChannels; c += 1) {
      const sample = Math.max(-1, Math.min(1, channelData[c][i]));
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      offset += 2;
    }
  }
  return buffer;
}
