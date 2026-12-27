# examples/scripts/2_get_dataset_resource.py

from open_ksa import get_dataset_resource


def test_get_dataset_resource():
    # Define the dataset ID to test
    dataset_id = "8b0dd655-2f5b-449c-a9d6-4d279e16e54e"

    # Call the function with the test dataset ID
    get_dataset_resource(dataset_id, verbose=True)


if __name__ == "__main__":
    test_get_dataset_resource()
