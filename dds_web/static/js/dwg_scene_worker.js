/* Parse large DWG scene JSON off the main thread. */
self.onmessage = async function (event) {
    "use strict";
    var id = event.data && event.data.id;
    var url = event.data && event.data.url;
    try {
        var response = await fetch(url, { credentials: "same-origin" });
        if (!response.ok) throw new Error("scene: HTTP " + response.status);
        var text = await response.text();
        var data = JSON.parse(text);
        self.postMessage({ id: id, data: data });
    } catch (error) {
        self.postMessage({ id: id, error: String(error && error.message || error) });
    }
};
