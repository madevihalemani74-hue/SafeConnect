
let countdownTimer = null;
let countdown = 5;
let sosCancelled = false;

const sosButton = document.getElementById("sosButton");
const cancelButton = document.getElementById("cancelButton");
const sosMessage = document.getElementById("sosMessage");

sosButton.addEventListener("click", () => {
    if (!currentPosition) {
        sosMessage.textContent =
            "Please start location and wait for GPS coordinates.";
        return;
    }

    countdown = 5;
    sosCancelled = false;
    sosButton.disabled = true;
    cancelButton.disabled = false;

    sosMessage.textContent = "SOS will activate in 5 seconds.";

    countdownTimer = setInterval(async () => {
        countdown--;

        if (countdown > 0) {
            sosMessage.textContent =
                "SOS activating in " + countdown + " seconds.";
        } else {
            clearInterval(countdownTimer);
            cancelButton.disabled = true;

            if (!sosCancelled) {
                await activateSOS();
            }
        }
    }, 1000);
});

cancelButton.addEventListener("click", () => {
    sosCancelled = true;
    clearInterval(countdownTimer);

    sosMessage.textContent = "SOS cancelled.";
    cancelButton.disabled = true;
    sosButton.disabled = false;
});

async function activateSOS() {
    try {
        const battery = await getBattery();

        const response = await fetch("/api/sos", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                latitude: currentPosition.coords.latitude,
                longitude: currentPosition.coords.longitude,
                accuracy: currentPosition.coords.accuracy,
                battery: battery
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "SOS failed");
        }

        activeAlertId = result.alert_id;
        sosMessage.textContent =
            "SOS activated! Alert ID: " + activeAlertId;

        startLocationTracking();

    } catch (error) {
        sosMessage.textContent = "Error: " + error.message;
    } finally {
        sosButton.disabled = false;
    }
}
