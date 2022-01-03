const { SlashCommandBuilder } = require('@discordjs/builders');
//const { queue, serverQueue } = require('./index.js');
//import queueStuff from './index';
//import queue from './index';
const { queue } = require('../queueMap.js');
const wait = require('util').promisify(setTimeout);

const { joinVoiceChannel } = require('@discordjs/voice');
const { IntegrationApplication } = require('discord.js');
const { createAudioPlayer, createAudioResource, StreamType, AudioPlayerStatus } = require('@discordjs/voice');
const playdl = require('play-dl');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('play')
		.setDescription('Plays a song.')
        .addStringOption(option => option.setName('song').setDescription('Enter the song name').setRequired(true)),
	async execute(interaction) {
        //serverQueue = queue.get(interaction.guildId);
        const arg1 = interaction.options.getString("song");
        const voiceChannel = interaction.member.voice.channel;
        var newQueue = false;

        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION \/
        // await wait(5000); milliseconds

        console.log("Play command used: " + arg1);
        
        
        // IF USER IS NOT IN VOICE CHANNEL
        if(!voiceChannel){
            await interaction.reply({content:"Please join a voice channel before playing.", ephemeral:false});
            return;
        }

        // IF NO SONG ARGUMENT AND BOT NOT IN CHANNEL (only activates if arg1 not required)
        if (!arg1 && !serverQueue){
            await interaction.reply({content:"You need to specify a song for the bot to join.", ephemeral:false});
            return;
        }
        
        
        
        if (!queue.get(interaction.guildId)){
            newQueue = true;
            const queueDetails = {
                textChannel: interaction.channel,
                voiceChannel: interaction.member.voice.channel,
                connection: null,
                songs: [],
                volume: 5,
                playing: false,
                loop: "off",
            }
            queue.set(interaction.guildId, queueDetails);
            // serverQueue = function() { return queue.get(interaction.guildId); }
            
            
            
            
            const connection = joinVoiceChannel({
                channelId: voiceChannel.id,
                guildId: voiceChannel.guild.id,
                adapterCreator: voiceChannel.guild.voiceAdapterCreator,
            });
            queue.get(interaction.guildId).connection = connection;

        }
        if (voiceChannel.id != queue.get(interaction.guildId).connection.channelId){
            const connection = joinVoiceChannel({
                channelId: voiceChannel.id,
                guildId: voiceChannel.guild.id,
                adapterCreator: voiceChannel.guild.voiceAdapterCreator,
            });
            queue.get(interaction.guildId).connection = connection;
            queue.get(interaction.guildId).voiceChannel = interaction.member.voice.channel;
        }
        
        if((arg1.startsWith('https') || arg1.startsWith('http') || arg1.startsWith('www') || arg1.startsWith('youtube') || arg1.startsWith('youtu.be')) && playdl.yt_validate(arg1) === 'video'){
            var videoInfo = await playdl.video_basic_info(arg1);
            songInfo = {
                title: videoInfo.video_details.title,
                url: videoInfo.video_details.url
            }
            queue.get(interaction.guildId).songs.push(songInfo);
        }else if((arg1.startsWith('https') || arg1.startsWith('http') || arg1.startsWith('www') || arg1.startsWith('youtube') || arg1.startsWith('youtu.be')) && playdl.yt_validate(arg1) === 'playlist') {
            const playlist = await playdl.playlist_info(arg1, { incomplete : true });

            //await playlist.fetch();

            const playlistSongs = await playlist.all_videos();
/*
            for (i = 1; i <= playlist.total_pages; i++) {
                playlistSongs.push(playlist.page(i));
            }
            */
            for (i = 0; i < playlistSongs.length; i++){
                song = {
                    title: playlistSongs[i].title,
                    url: playlistSongs[i].url
                }
                queue.get(interaction.guildId).songs.push(song);
            }
            songInfo = {
                title: playlist.title,
                url: playlist.url
            }

        } else{
            const searchResults = await playdl.search(arg1, { limit : 1 });
            if (searchResults.length < 1){
                await interaction.reply({content:":x: No results found. Try a different search term.", ephemeral:false});
                return;
            }
            songInfo = {
                title: searchResults[0].title,
                url: searchResults[0].url
            }
            queue.get(interaction.guildId).songs.push(songInfo);
        }
        
        var currentSong = {
            title: songInfo.title,
            url: songInfo.url,
        }
        

        const connection = queue.get(interaction.guildId).connection;


        


        async function playSequence(){
            if (!player){
                player = createAudioPlayer();
                module.exports = {
                    player,
                }
            }
            
            currentSong = queue.get(interaction.guildId).songs[0];
            let stream = await playdl.stream(currentSong.url);
            const resource = createAudioResource(stream.stream, {inputType: StreamType.Arbitrary, inlineVolume: true});
            resource.volume.setVolume(1);

            connection.subscribe(player);
            player.play(resource);
            queue.get(interaction.guildId).playing = true;
            console.log("Playing " + currentSong.title);
        }
        if(newQueue){
            await interaction.reply({content:"Searched: `" + arg1 + "`\nPlaying:\n\n`" + currentSong.title + "` (" +  currentSong.url + ")", ephemeral:false});
            
                
                playSequence();
                
                
                
                player.on(AudioPlayerStatus.Idle, () => {
                    if(queue.get(interaction.guildId).loop == "off"){
                        queue.get(interaction.guildId).songs.shift();
                        if (queue.get(interaction.guildId).songs.length > 0){
                            playSequence();
                            
                        }else{
                            queue.get(interaction.guildId).playing = false;
                            return;
                        }
                        
                    }else if(queue.get(interaction.guildId).loop == "queue"){
                        queue.get(interaction.guildId).songs.push(queue.get(interaction.guildId).songs.shift());
                        playSequence();
                        console.log("qloop???");
                    }else if(queue.get(interaction.guildId).loop == "song"){
                        playSequence();
                        console.log("sloop???");
                    }

                });
                
                
            
        }else if(queue.get(interaction.guildId).songs.length > 1){
            await interaction.reply({content: "Searched: `" + arg1 + "`\nAdded to queue:\n\n`" + currentSong.title + "` (" + currentSong.url + ")", ephemeral:false});
            
            
            return;
        }else{
            await interaction.reply({content:"Searched: `" + arg1 + "`\nPlaying:\n\n`" + currentSong.title + "` (" +  currentSong.url + ")", ephemeral:false});
            
            playSequence();
        }
            

        
        
	},
};
