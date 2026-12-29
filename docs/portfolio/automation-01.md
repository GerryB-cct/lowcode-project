# Automation 01: Custom photo images

## Business problem
An image is sent by a customer via a form for use in a custom photo product. At the moment I open the e-mail, download the image, and then move it to a folder where it waits until it is sent to the printing company. It would be useful if the image were sent straight to the waiting folder as soon as it is received.

This is a step that I perform up to three or four times daily, in all maybe 10 minutes per day.

## Trigger
A customer submits the form. This is a webhook, not a poll.

## Steps
1. Website receives a form with an image, customer name and email.
2. Website sends the image via webhook to Make.
3. Make saves the image in the "TO PRINT" folder in OneDrive, which then synchronises to my PC (C:\Users\VelzyG\OneDrive - Gerry Brannigan\TO PRINT).
4. Make adds a row to an Excel spreadsheet in OneDrive with the date received, name, email and filename.

Images of working process:

![Make workflow 1](img/Automation-01a.png)

![Make workflow 2](img/Automation-01b.png)

![Make workflow 3](img/Automation-01c.png)

![Make workflow 4](img/Automation-01d.png)

## Failure questions

### What if it fires twice?
If the same submission is sent twice, the filename is the same, so OneDrive replaces the file and there is still one copy, but Excel gets a second row. If the customer submits the form twice, each gets a new number, so two copies and two rows are saved.

### What if a step fails halfway?
The customer still sees the "received" message, so they would not know. The photo might not reach the TO PRINT folder. It isn't lost, because the website keeps it for 60 days. If the website can't reach Make, it shows "Failed" and I can press Send again. This happened during testing: Make wasn't listening, and the website showed "Failed: the webhook answered 410". If Make receives it but OneDrive or Excel fails, the website still says "Sent", so I would have to check Make's history.

### What data crosses a third party, and is any of it personal?
The customer's name, email address and photo go to Make. The photo goes to Microsoft OneDrive, with the customer's name in the filename. The Excel spreadsheet, also in OneDrive, holds the name, email address and filename. The website also emails me all of it through Brevo and Gmail. Names and email addresses are personal data, and so is a photo if someone can be recognised in it. The website deletes photos after 60 days, but the copies in OneDrive and email, and the Excel records, stay until I delete them, so I only tested with my own photos.

## Extended with generated code
If the image that is sent is too low resolution, it may require a request for a new image from the customer, however I wouldn't know this until I look at the image. I created a Flask application that looks at the image and tests whether its resolution is below 140dpi.

A watcher polls the TO PRINT folder every 5 seconds and when it finds a new photo, passes it to the Flask application, which tests the resolution and replies. If the resolution is too low, the watcher shows an onscreen popup with a warning that the image needs attention.

Images of the process:

![Popup 1](img/Extended-Popup.png)

![Popup 2](img/Extended-Popup2.png)

![Process](img/Extended-process.png)

### Tests

| Test | Status | Reply |
|---|---|---|
| Good input | 200 | 67 dpi, "low_resolution":true |
| Missing field | 400 | filename is required. |
| Empty body | 400 | Send a JSON object with filename and image_base64. |
| Bad email | 400 | email is not a valid email address. |
| Very long name | 400 | name is too long (the limit is 100 characters). |
| Not a JPEG | 400 | The image is not a JPEG. |

![Test results](img/Extended-Tests.png)

## Stretch goal
I put a small file into the TO PRINT folder, then removed it and replaced it:

- The first time I put it in, after a few seconds the popup appeared.
- When I removed it and then replaced it, no popup appeared and the watcher message was "emailsig.jpg: 18 dpi, too low (you were told before)".

The same payload twice makes one record, so there is no second popup.

Two photos are "the same" if the filename and the image are both identical. The website puts its submission number in the filename, so a webhook that is sent twice matches.

![Same photo twice](img/Idempotent.png)