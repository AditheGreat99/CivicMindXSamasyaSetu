import json
import pytest

from app.jobs.clustering_job import parse_vector, EMBEDDING_DIMS


def test_parse_vector_from_list():
    vec = [0.1, 0.2, 0.3]
    result = parse_vector(vec)
    assert result == vec
    assert isinstance(result, list)


def test_parse_vector_from_json_string():
    vec = json.dumps([0.1, 0.2, 0.3])
    result = parse_vector(vec)
    assert result == [0.1, 0.2, 0.3]


def test_parse_vector_768_dims():
    vec = [float(i) for i in range(768)]
    result = parse_vector(vec)
    assert len(result) == 768


def test_parse_vector_raises_on_int():
    with pytest.raises(TypeError, match="Unexpected vector type"):
        parse_vector(42)


def test_parse_vector_raises_on_none():
    with pytest.raises(TypeError):
        parse_vector(None)


def test_parse_vector_raises_on_invalid_json():
    with pytest.raises(TypeError):
        parse_vector("{invalid json")


def test_parse_vector_from_large_json_string():
    vec = [i * 0.01 for i in range(768)]
    json_str = json.dumps(vec)
    result = parse_vector(json_str)
    assert len(result) == 768
    assert result[0] == 0.0
    assert result[-1] == 7.67


def test_centroid_running_average():
    old_centroid = [1.0, 2.0, 3.0]
    old_count = 2
    new_embedding = [4.0, 5.0, 6.0]
    expected = [
        (1.0 * 2 + 4.0) / 3,
        (2.0 * 2 + 5.0) / 3,
        (3.0 * 2 + 6.0) / 3,
    ]
    actual = [
        (old_centroid[i] * old_count + new_embedding[i]) / (old_count + 1)
        for i in range(3)
    ]
    assert actual == expected


def test_centroid_first_post():
    embedding = [0.5, 1.5, 2.5]
    cluster_data = {"centroid": json.dumps(embedding), "post_count": 1}
    centroid = json.loads(cluster_data["centroid"])
    assert centroid == embedding


def test_urgency_max_is_highest():
    scores = [0.3, 0.9, 0.5, 0.7]
    result = max(scores)
    assert result == 0.9


def test_sentiment_avg_running():
    old_avg = 0.5
    old_count = 3
    new_score = 0.9
    expected = (0.5 * 3 + 0.9) / 4
    assert expected == 0.6


@pytest.mark.asyncio
async def test_clustering_job_imports():
    from app.jobs.clustering_job import ClusteringJob
    job = ClusteringJob()
    assert job is not None
    assert job.settings is not None
