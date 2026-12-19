# AI Integration

All AI work goes through one interface, `AIProvider` (`backend/app/ai/base.py`). Product, stock,
dashboard and report modules never import a provider directly; they call the registry
(`backend/app/ai/registry.py`), which builds whichever provider the Super Admin made default.

## The interface

| Method | Purpose |
|---|---|
| `initialize()` | Load weights / open client, validate configuration |
| `detect_objects(frame)` | Return object boxes in a frame |
| `identify_product(crop, index)` | Return best matching SKU + confidence, or no match |
| `train_model(images_by_product)` | Build the provider's index / model, return a version artifact |
| `get_confidence(match)` | Normalised 0–1 confidence |
| `get_provider_status()` | ready / needs configuration / error, with a message |
| `get_model_version()` | Version string of the active model |
| `capabilities()` | What this provider really supports (shown on the Technology page) |
| `config_schema()` | Fields the admin must fill in (secrets are stored encrypted) |

## Providers and what each really supports

| Provider | Status | Detection | Identification | Training | Needs |
|---|---|---|---|---|---|
| **OpenCV local** (default) | Implemented, tested | Background-subtraction motion detection | ORB keypoints + RANSAC geometric check + colour histogram | Local feature index, seconds | Nothing |
| **YOLO (Ultralytics)** | Implemented, tested | YOLOv8n pretrained detector (+ optional motion) | Cosine similarity of YOLOv8n-cls embeddings | Local embedding index | `pip install ultralytics` (weights download once) |
| **Google Cloud Vision** | Adapter implemented, not tested live | Object localisation API | Vision Product Search | Cloud-managed product set | API key, project, product set (see below) |
| **AWS Rekognition** | Adapter implemented, not tested live | DetectLabels | Custom Labels model (labels = SKUs) | Cloud-managed | Region, access keys, model ARN |

Not every provider trains the same way, and the app does not pretend they do:

- **Local index (OpenCV, YOLO):** pressing *Train* runs a background job that reads every
  reference image, extracts features, measures leave-one-out accuracy, and saves a new model version.
- **Cloud-managed (Google, AWS):** the model lives in the cloud account. *Models & Jobs → Export training
  images* downloads a zip with every reference image sorted by SKU, plus the exact import file each service
  reads (`product_search_import.csv` for Google Product Search, `output.manifest` for AWS Custom Labels)
  and a README with the upload steps. Uploading it directly from the app (instead of you uploading the
  folder) is **pending**, because it needs write access to your bucket.
- **Custom YOLO detector fine-tuning** (training new box detectors) is **pending**: it needs labelled
  bounding boxes and a GPU.

## Training pipeline

1. Images added in Product Management are stored but **not yet learned**. The product shows *Pending*.
2. *AI Chatbot Training → Product / Object Training → Train* queues a `train` job.
3. The worker sets products to *Processing*, builds the index, and writes `ai_models` (version, accuracy)
   and `product_embeddings`. Products become *Completed*.
4. On error the job and products become *Failed* with the message; *Retry* re-queues it.
5. Old model versions are kept; you can re-activate one from *Models & Jobs*.

## Live identification

Per frame (in the worker, never in the web API): detect → keep boxes inside counting zones →
identify each box against the active model → if confidence < threshold, mark *Unknown* →
tracker assigns a tracking ID → counting rules decide stock in/out once per object
(see CAMERA_INTEGRATION.md and the Stock Rules page).

## Switching provider

Super Admin → Technology → AI Provider: fill configuration → *Test connection* → *Make default*.
Switching validates the configuration first, records history, keeps all products, images and stock,
and can be rolled back. Products need one training run on the new provider (its index format differs).

## Setting up the cloud providers

**Google Cloud Vision**
1. In Google Cloud Console, create a project and enable *Cloud Vision API*.
2. Create an API key (APIs & Services → Credentials), restrict it to the Vision API.
3. For identification, download the dataset (Models & Jobs → Export training images → Google Cloud Vision),
   upload it to your Cloud Storage bucket and import `product_search_import.csv` (steps in its README).
4. Paste API key, project ID, location and product set ID in Technology → Google Cloud Vision.

**AWS Rekognition**
1. Create an IAM user with `rekognition:DetectLabels` and `rekognition:DetectCustomLabels`.
2. Download the dataset (Models & Jobs → Export training images → AWS Rekognition), upload it to S3,
   create a Custom Labels dataset from `output.manifest`, train and start the model.
3. Paste region, access key, secret key and the model version ARN in Technology → AWS Rekognition.

Keys are encrypted in the database and never returned to the browser.

## Adding another provider

Create `backend/app/ai/providers/<name>.py` with a class implementing `AIProvider`, add it to
`AI_PROVIDERS` in `registry.py`. No other module changes.
