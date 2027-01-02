## 2027-01-02 — A resource can name services on other devices that may lease it

- One machine can be two devices, such as Windows and the Linux inside it, sharing one card. A service token saw only its own device's resources, so a service on the other side got `404`. `PATCH /resources/{id} {"lease_services": ["<service id>"]}`, by the manager of the resource's device, lets it read and lease that one resource as itself. The card keeps one record and one queue.
