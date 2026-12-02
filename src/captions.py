"""Platform caption helpers backed by dynamic content-derived SEO.

The old fixed brand hashtag set has been removed.  Every helper delegates to
``src.seo.generate_metadata`` so title, captions, hashtags and tags are built
from the individual reel's actual content at publish time.
"""

from . import seo

MAX_YT_TITLE = seo.MAX_YOUTUBE_TITLE


def metadata(script, item=None, ai_provider=None, previous_metadata=None):
    return seo.generate_metadata(
        script,
        item=item,
        ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )


def instagram_caption(script, item=None, ai_provider=None,
                      previous_metadata=None):
    return metadata(
        script, item=item, ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )["instagram"]["caption"]


def facebook_description(script, item=None, ai_provider=None,
                         previous_metadata=None):
    return metadata(
        script, item=item, ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )["facebook"]["description"]


def youtube_title(script, item=None, ai_provider=None,
                  previous_metadata=None):
    return metadata(
        script, item=item, ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )["youtube"]["title"]


def youtube_description(script, item=None, ai_provider=None,
                        previous_metadata=None):
    return metadata(
        script, item=item, ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )["youtube"]["description"]


def youtube_tags(script, item=None, ai_provider=None,
                 previous_metadata=None):
    return metadata(
        script, item=item, ai_provider=ai_provider,
        previous_metadata=previous_metadata,
    )["youtube"]["tags"]
