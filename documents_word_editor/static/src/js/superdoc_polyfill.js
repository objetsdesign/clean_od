/*
 * Odoo servi en HTTP (hors localhost) : le navigateur n'est pas en « contexte
 * sécurisé » et ne fournit pas crypto.subtle ni crypto.randomUUID. Le moteur
 * de l'éditeur Word s'en sert pour calculer des empreintes (digest).
 * Ce fichier fournit des versions JavaScript de crypto.subtle.digest
 * (SHA-1, SHA-256, SHA-384, SHA-512) et de crypto.randomUUID, uniquement
 * quand le navigateur ne les fournit pas. En HTTPS, rien n'est modifié.
 */
(function () {
    "use strict";
    var c = window.crypto;
    if (!c) { return; }

    function toBytes(data) {
        if (data instanceof ArrayBuffer) { return new Uint8Array(data); }
        if (ArrayBuffer.isView(data)) { return new Uint8Array(data.buffer, data.byteOffset, data.byteLength); }
        throw new TypeError("digest: BufferSource attendu");
    }

    // Remplissage Merkle–Damgård (blockSize 64 ou 128 octets, longueur sur 8 ou 16 octets)
    function pad(bytes, blockSize, lenBytes) {
        var bitLen = bytes.length * 8;
        var total = Math.ceil((bytes.length + 1 + lenBytes) / blockSize) * blockSize;
        var out = new Uint8Array(total);
        out.set(bytes);
        out[bytes.length] = 0x80;
        var hi = Math.floor(bitLen / 0x100000000), lo = bitLen >>> 0;
        var v = new DataView(out.buffer);
        v.setUint32(total - 8, hi, false);
        v.setUint32(total - 4, lo, false);
        return out;
    }

    function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }

    function sha1(bytes) {
        var m = pad(bytes, 64, 8), v = new DataView(m.buffer), w = new Uint32Array(80);
        var h0 = 0x67452301, h1 = 0xEFCDAB89, h2 = 0x98BADCFE, h3 = 0x10325476, h4 = 0xC3D2E1F0;
        for (var off = 0; off < m.length; off += 64) {
            for (var i = 0; i < 16; i++) { w[i] = v.getUint32(off + i * 4, false); }
            for (i = 16; i < 80; i++) { var t = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]; w[i] = (t << 1) | (t >>> 31); }
            var a = h0, b = h1, cc = h2, d = h3, e = h4;
            for (i = 0; i < 80; i++) {
                var f, k;
                if (i < 20) { f = (b & cc) | (~b & d); k = 0x5A827999; }
                else if (i < 40) { f = b ^ cc ^ d; k = 0x6ED9EBA1; }
                else if (i < 60) { f = (b & cc) | (b & d) | (cc & d); k = 0x8F1BBCDC; }
                else { f = b ^ cc ^ d; k = 0xCA62C1D6; }
                var tmp = (((a << 5) | (a >>> 27)) + f + e + k + w[i]) >>> 0;
                e = d; d = cc; cc = (b << 30) | (b >>> 2); b = a; a = tmp;
            }
            h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + cc) >>> 0; h3 = (h3 + d) >>> 0; h4 = (h4 + e) >>> 0;
        }
        return words32([h0, h1, h2, h3, h4]);
    }

    var K256 = new Uint32Array([
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);

    function sha256(bytes) {
        var m = pad(bytes, 64, 8), v = new DataView(m.buffer), w = new Uint32Array(64);
        var h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
        for (var off = 0; off < m.length; off += 64) {
            for (var i = 0; i < 16; i++) { w[i] = v.getUint32(off + i * 4, false); }
            for (i = 16; i < 64; i++) {
                var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
                var s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
                w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
            }
            var a = h[0], b = h[1], cc = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
            for (i = 0; i < 64; i++) {
                var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
                var ch = (e & f) ^ (~e & g);
                var t1 = (hh + S1 + ch + K256[i] + w[i]) >>> 0;
                var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
                var maj = (a & b) ^ (a & cc) ^ (b & cc);
                var t2 = (S0 + maj) >>> 0;
                hh = g; g = f; f = e; e = (d + t1) >>> 0; d = cc; cc = b; b = a; a = (t1 + t2) >>> 0;
            }
            h[0] += a; h[1] += b; h[2] += cc; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
        }
        return words32(h);
    }

    // SHA-512 / SHA-384 avec BigInt (64 bits)
    var K512 = [
        "428a2f98d728ae22", "7137449123ef65cd", "b5c0fbcfec4d3b2f", "e9b5dba58189dbbc", "3956c25bf348b538", "59f111f1b605d019",
        "923f82a4af194f9b", "ab1c5ed5da6d8118", "d807aa98a3030242", "12835b0145706fbe", "243185be4ee4b28c", "550c7dc3d5ffb4e2",
        "72be5d74f27b896f", "80deb1fe3b1696b1", "9bdc06a725c71235", "c19bf174cf692694", "e49b69c19ef14ad2", "efbe4786384f25e3",
        "0fc19dc68b8cd5b5", "240ca1cc77ac9c65", "2de92c6f592b0275", "4a7484aa6ea6e483", "5cb0a9dcbd41fbd4", "76f988da831153b5",
        "983e5152ee66dfab", "a831c66d2db43210", "b00327c898fb213f", "bf597fc7beef0ee4", "c6e00bf33da88fc2", "d5a79147930aa725",
        "06ca6351e003826f", "142929670a0e6e70", "27b70a8546d22ffc", "2e1b21385c26c926", "4d2c6dfc5ac42aed", "53380d139d95b3df",
        "650a73548baf63de", "766a0abb3c77b2a8", "81c2c92e47edaee6", "92722c851482353b", "a2bfe8a14cf10364", "a81a664bbc423001",
        "c24b8b70d0f89791", "c76c51a30654be30", "d192e819d6ef5218", "d69906245565a910", "f40e35855771202a", "106aa07032bbd1b8",
        "19a4c116b8d2d0c8", "1e376c085141ab53", "2748774cdf8eeb99", "34b0bcb5e19b48a8", "391c0cb3c5c95a63", "4ed8aa4ae3418acb",
        "5b9cca4f7763e373", "682e6ff3d6b2b8a3", "748f82ee5defb2fc", "78a5636f43172f60", "84c87814a1f0ab72", "8cc702081a6439ec",
        "90befffa23631e28", "a4506cebde82bde9", "bef9a3f7b2c67915", "c67178f2e372532b", "ca273eceea26619c", "d186b8c721c0c207",
        "eada7dd6cde0eb1e", "f57d4f7fee6ed178", "06f067aa72176fba", "0a637dc5a2c898a6", "113f9804bef90dae", "1b710b35131c471b",
        "28db77f523047d84", "32caab7b40c72493", "3c9ebe0a15c9bebc", "431d67c49c100d4c", "4cc5d4becb3e42b6", "597f299cfc657e2a",
        "5fcb6fab3ad6faec", "6c44198c4a475817"];
    var IV512 = ["6a09e667f3bcc908", "bb67ae8584caa73b", "3c6ef372fe94f82b", "a54ff53a5f1d36f1",
                 "510e527fade682d1", "9b05688c2b3e6c1f", "1f83d9abfb41bd6b", "5be0cd19137e2179"];
    var IV384 = ["cbbb9d5dc1059ed8", "629a292a367cd507", "9159015a3070dd17", "152fecd8f70e5939",
                 "67332667ffc00b31", "8eb44a8768581511", "db0c2e0d64f98fa7", "47b5481dbefa4fa4"];

    function sha512(bytes, ivHex, outWords) {
        var MASK = (1n << 64n) - 1n;
        var K = K512.map(function (x) { return BigInt("0x" + x); });
        var H = ivHex.map(function (x) { return BigInt("0x" + x); });
        var m = pad(bytes, 128, 16), v = new DataView(m.buffer), w = new Array(80);
        var r = function (x, n) { return ((x >> BigInt(n)) | (x << BigInt(64 - n))) & MASK; };
        for (var off = 0; off < m.length; off += 128) {
            for (var i = 0; i < 16; i++) { w[i] = v.getBigUint64(off + i * 8, false); }
            for (i = 16; i < 80; i++) {
                var s0 = r(w[i - 15], 1) ^ r(w[i - 15], 8) ^ (w[i - 15] >> 7n);
                var s1 = r(w[i - 2], 19) ^ r(w[i - 2], 61) ^ (w[i - 2] >> 6n);
                w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & MASK;
            }
            var a = H[0], b = H[1], cc = H[2], d = H[3], e = H[4], f = H[5], g = H[6], hh = H[7];
            for (i = 0; i < 80; i++) {
                var S1 = r(e, 14) ^ r(e, 18) ^ r(e, 41);
                var ch = (e & f) ^ (~e & MASK & g);
                var t1 = (hh + S1 + ch + K[i] + w[i]) & MASK;
                var S0 = r(a, 28) ^ r(a, 34) ^ r(a, 39);
                var maj = (a & b) ^ (a & cc) ^ (b & cc);
                var t2 = (S0 + maj) & MASK;
                hh = g; g = f; f = e; e = (d + t1) & MASK; d = cc; cc = b; b = a; a = (t1 + t2) & MASK;
            }
            H[0] = (H[0] + a) & MASK; H[1] = (H[1] + b) & MASK; H[2] = (H[2] + cc) & MASK; H[3] = (H[3] + d) & MASK;
            H[4] = (H[4] + e) & MASK; H[5] = (H[5] + f) & MASK; H[6] = (H[6] + g) & MASK; H[7] = (H[7] + hh) & MASK;
        }
        var out = new ArrayBuffer(outWords * 8), ov = new DataView(out);
        for (var j = 0; j < outWords; j++) { ov.setBigUint64(j * 8, H[j], false); }
        return out;
    }

    function words32(words) {
        var out = new ArrayBuffer(words.length * 4), v = new DataView(out);
        for (var i = 0; i < words.length; i++) { v.setUint32(i * 4, words[i], false); }
        return out;
    }

    function digest(algorithm, data) {
        try {
            var name = String((algorithm && algorithm.name) || algorithm).toUpperCase().replace("_", "-");
            var bytes = toBytes(data);
            var result;
            if (name === "SHA-1") { result = sha1(bytes); }
            else if (name === "SHA-256") { result = sha256(bytes); }
            else if (name === "SHA-384") { result = sha512(bytes, IV384, 6); }
            else if (name === "SHA-512") { result = sha512(bytes, IV512, 8); }
            else { return Promise.reject(new Error("digest: algorithme non pris en charge : " + name)); }
            return Promise.resolve(result);
        } catch (err) {
            return Promise.reject(err);
        }
    }

    if (!c.subtle) {
        try {
            Object.defineProperty(c, "subtle", { value: { digest: digest }, configurable: true });
            console.info("Éditeur Word : page en HTTP, crypto.subtle.digest fourni en JavaScript.");
        } catch (e) { /* ignore */ }
    }
    if (typeof c.randomUUID !== "function" && typeof c.getRandomValues === "function") {
        try {
            Object.defineProperty(c, "randomUUID", {
                configurable: true,
                value: function () {
                    var b = c.getRandomValues(new Uint8Array(16));
                    b[6] = (b[6] & 0x0f) | 0x40;
                    b[8] = (b[8] & 0x3f) | 0x80;
                    var h = Array.prototype.map.call(b, function (x) { return (x + 0x100).toString(16).slice(1); }).join("");
                    return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
                },
            });
        } catch (e) { /* ignore */ }
    }
    window.__wdDigestPolyfill = digest;
})();
