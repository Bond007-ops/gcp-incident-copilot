variable "bug_dataset" {
  description = "Existing dataset in the same region as the cluster."
  type        = string
  default     = "code_assist_bugs"
}

resource "google_bigquery_dataset_iam_member" "bug_reader" {
  project    = var.project_id
  dataset_id = var.bug_dataset
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.app_sa.email}"
}
