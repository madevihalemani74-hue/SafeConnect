
async function updateStatus(alertId, status) {
    try {
        const response = await fetch(
            `/api/alert/${alertId}/status`,
            {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({status: status})
            }
        );

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Update failed");
        }

        alert("Alert status updated to " + status);
        location.reload();

    } catch (error) {
        alert(error.message);
    }
}
