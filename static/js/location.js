
let watchId = null;
let currentPosition = null;
let activeAlertId = null;
let map = null;
let marker = null;

function initializeMap() {
    if (!map) {
        map = L.map("map").setView([15.3647, 75.1240], 13);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: "&copy; OpenStreetMap contributors"
        }).addTo(map);
    }
}

async function getBattery() {
    if (!navigator.getBattery) return null;
    try {
        const battery = await navigator.getBattery();
        return Math.round(battery.level * 100);
    } catch {
        return null;
    }
}

async function sendLocation(position) {
    if (!activeAlertId) return;

    const battery = await getBattery();

    const payload = {
        alert_id: activeAlertId,
        latitude: position.coords.latitude,
        longitude: position.coords.longitude,
        accuracy: position.coords.accuracy,
        battery: battery
    };

    try {
        const response = await fetch("/api/location", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            console.error("Location save failed:", await response.text());
        }
    } catch (error) {
        console.error("Location error:", error);
    }
}

function updateLocation(position) {
    currentPosition = position;

    const lat = position.coords.latitude;
    const lng = position.coords.longitude;

    document.getElementById("latitude").textContent = lat.toFixed(6);
    document.getElementById("longitude").textContent = lng.toFixed(6);
    document.getElementById("accuracy").textContent =
        position.coords.accuracy.toFixed(1) + " metres";

    document.getElementById("locationStatus").textContent = "GPS location received";

    initializeMap();

    if (marker) {
        marker.setLatLng([lat, lng]);
    } else {
        marker = L.marker([lat, lng]).addTo(map)
            .bindPopup("Your current location");
    }

    map.setView([lat, lng], 16);

    sendLocation(position);
}

function startLocationTracking() {
    if (!navigator.geolocation) {
        alert("Geolocation is not supported by your browser.");
        return;
    }

    if (watchId !== null) return;

    document.getElementById("locationStatus").textContent =
        "Waiting for GPS permission...";

    watchId = navigator.geolocation.watchPosition(
        updateLocation,
        error => {
            document.getElementById("locationStatus").textContent =
                "GPS error: " + error.message;
        },
        {
            enableHighAccuracy: true,
            maximumAge: 5000,
            timeout: 15000
        }
    );
}

function stopLocationTracking() {
    if (watchId !== null) {
        navigator.geolocation.clearWatch(watchId);
        watchId = null;
    }
    activeAlertId = null;
    document.getElementById("locationStatus").textContent =
        "Location tracking stopped";
}

document.getElementById("startLocation").addEventListener(
    "click", startLocationTracking
);

document.getElementById("stopLocation").addEventListener(
    "click", stopLocationTracking
);

getBattery().then(value => {
    document.getElementById("battery").textContent =
        value === null ? "Not available" : value + "%";
});
