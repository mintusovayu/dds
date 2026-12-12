/**
 * DdsByteLru — bounded LRU with both entry and byte limits.
 *
 * Used by frontend scene/overlay caches where one entry can be much
 * larger than another; a count-only cache can retain hundreds of MiB.
 */
(function (root) {
    "use strict";

    function ByteLru(maxEntries, maxBytes, weigh) {
        this._maxEntries = Math.max(1, Number(maxEntries) || 1);
        this._maxBytes = Math.max(1, Number(maxBytes) || 1);
        this._weigh = typeof weigh === "function" ? weigh : function () {
            return 1;
        };
        this._items = new Map();
        this._bytes = 0;
        this._evictions = 0;
        this._rejections = 0;
    }

    ByteLru.prototype._weight = function (value) {
        var weight = Math.max(0, Number(this._weigh(value)) || 0);
        return weight;
    };

    ByteLru.prototype._delete = function (key) {
        var entry = this._items.get(key);
        if (!entry) return false;
        this._items.delete(key);
        this._bytes -= entry.weight;
        return true;
    };

    ByteLru.prototype.get = function (key) {
        var entry = this._items.get(key);
        if (!entry) return null;
        this._items.delete(key);
        this._items.set(key, entry);
        return entry.value;
    };

    ByteLru.prototype.has = function (key) {
        return this._items.has(key);
    };

    ByteLru.prototype.set = function (key, value) {
        var weight = this._weight(value);
        if (weight > this._maxBytes) {
            this._rejections += 1;
            return false;
        }
        this._delete(key);
        this._items.set(key, { value: value, weight: weight });
        this._bytes += weight;
        while (this._items.size > this._maxEntries ||
                this._bytes > this._maxBytes) {
            var oldest = this._items.keys().next().value;
            this._delete(oldest);
            this._evictions += 1;
        }
        return true;
    };

    ByteLru.prototype.clear = function () {
        this._items.clear();
        this._bytes = 0;
    };

    ByteLru.prototype.stats = function () {
        return {
            entries: this._items.size,
            bytes: this._bytes,
            max_entries: this._maxEntries,
            max_bytes: this._maxBytes,
            evictions: this._evictions,
            rejections: this._rejections,
        };
    };

    root.DdsByteLru = ByteLru;
}(typeof window !== "undefined" ? window : globalThis));
